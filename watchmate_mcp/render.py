"""계산 결과를 부모에게 보여 줄 마크다운으로 만든다. 표 중심, 결론은 제목 한 줄."""

from __future__ import annotations

from .timecalc import (
    STATUS_CANDIDATE,
    DayResult,
    Slot,
    duration_text,
    hhmm,
)

NOTE_MAX = 30
RETRY_HINT = "요일, 하원 시각, 본인 도착 시각(또는 출발 시각과 이동 시간)을 넣어 다시 보내 주세요."


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())


def _span(s: int, e: int) -> str:
    return f"{hhmm(s)}-{hhmm(e)}"


def _short_note(note: str) -> str:
    note = " ".join(note.split())
    return note if len(note) <= NOTE_MAX else note[: NOTE_MAX - 1] + "…"


def _waiting_label(slot: Slot) -> str:
    status = "확정 후보" if slot.status == STATUS_CANDIDATE else "대기"
    text = f"{slot.person} {status}"
    if slot.timed:
        text += f" {_span(slot.start, slot.end)}"
    if slot.note:
        text += f' "{_short_note(slot.note)}"'
    return text


def _gap_summary(day: DayResult) -> str:
    if not day.gaps:
        return "빈칸 없음"
    if len(day.gaps) == 1:
        return f"빈칸 1곳, {duration_text(day.gap_minutes)}"
    return f"빈칸 {len(day.gaps)}곳, 총 {duration_text(day.gap_minutes)}"


def _message_blocks(days: list[DayResult], with_day: bool) -> list[str]:
    blocks = []
    for d in days:
        multi_gap = len(d.gaps) > 1
        for g in d.gaps:
            prefix = []
            if with_day:
                prefix.append(d.short)
            if with_day or multi_gap:
                prefix.append(_span(g.start, g.end))
            head = " ".join(prefix)
            title = f"{g.recipient}에게 보낼 문장" if g.recipient else "받는 사람을 골라 주세요"
            if head:
                title = f"{head} · {title}"
            blocks.append(f"{title}\n> {g.message}")
    return blocks


def _footer(days: list[DayResult]) -> list[str]:
    lines = []
    waiting = [w for d in days for g in d.gaps for w in g.pending_people]
    names = list(dict.fromkeys(w.person for w in waiting))
    if len(names) == 1:
        lines.append(f"{names[0]} 답이 확실해지면 시간표에서 확정으로 고쳐 다시 보내 주세요.")
    elif names:
        lines.append("대기나 확정 후보가 확실해지면 시간표에서 확정으로 고쳐 다시 보내 주세요.")
    for d in days:
        if d.skipped_reason:
            lines.append(f"{d.full}: {d.skipped_reason}.")
    notes = [n for d in days for n in d.notes]
    if notes:
        lines.append("참고: " + ", ".join(dict.fromkeys(notes)))
    return lines


def render_nothing(days: list[DayResult], period: str | None) -> str:
    title = f"{period} 하원 시간표" if period else "하원 시간표"
    lines = [f"**{title}** · 계산할 수 없어요"]
    lines.append("\n".join([*(_footer(days)), RETRY_HINT]))
    return "\n\n".join(lines)


def render_day(day: DayResult) -> str:
    parts = [f"**{day.full} 하원 시간표** · {_gap_summary(day)}"]

    if day.need_minutes == 0:
        parts.append(
            f"본인이 {hhmm(day.arrival)}에 도착해서 하원 {hhmm(day.pickup)}부터 직접 맡아요."
        )
        footer = _footer([day])
        if footer:
            parts.append("\n".join(footer))
        return "\n\n".join(parts)

    rows: list[tuple[int, int, str]] = []
    for c in day.confirmed:
        rows.append((c.start, c.end, f"| {_span(c.start, c.end)} | {_cell(c.person)} | 확정 |"))
    for g in day.gaps:
        who = "없음"
        if g.pending_people:
            who += " (" + ", ".join(_waiting_label(w) for w in g.pending_people) + ")"
        rows.append(
            (g.start, g.end,
             f"| {_span(g.start, g.end)} | {_cell(who)} | **빈칸 {duration_text(g.minutes)}** |")
        )
    rows.sort(key=lambda r: (r[0], r[1]))

    arrival = "도착"
    if day.arrival_basis:
        arrival += f" ({day.arrival_basis})"
    table = [
        "| 시간 | 누가 | 상태 |",
        "|---|---|---|",
        f"| {hhmm(day.pickup)} | - | 하원 |",
        *[r[2] for r in rows],
        f"| {hhmm(day.arrival)} | 본인 | {arrival} |",
    ]
    parts.append("\n".join(table))

    extra = [f"검산: {day.check_text}"]
    if day.unavailable:
        extra.append("불가: " + ", ".join(dict.fromkeys(_cell(u.person) for u in day.unavailable)))
    parts.append("\n".join(extra))

    parts.extend(_message_blocks([day], with_day=False))
    footer = _footer([day])
    if footer:
        parts.append("\n".join(footer))
    return "\n\n".join(parts)


def render_week(days: list[DayResult], period: str | None) -> str:
    done = [d for d in days if not d.skipped_reason]
    gap_count = sum(len(d.gaps) for d in done)
    gap_total = sum(d.gap_minutes for d in done)
    title = f"{period} 하원 시간표" if period else "하원 시간표"
    summary = "빈칸 없음" if gap_count == 0 else f"빈칸 {gap_count}곳, 총 {duration_text(gap_total)}"
    parts = [f"**{title}** · {summary}"]

    table = [
        "| 요일 | 하원 → 본인 도착 | 맡는 사람 | 빈칸 | 검산(분) |",
        "|---|---|---|---|---|",
    ]
    for d in done:
        span = f"{hhmm(d.pickup)} → {hhmm(d.arrival)}"
        people = list(dict.fromkeys(c.person for c in d.confirmed))
        waiting = [_waiting_label(w) for w in d.pending]
        who = ", ".join(people) if people else "-"
        if waiting:
            who += " (" + ", ".join(waiting) + ")"
        if d.need_minutes == 0:
            who, gaps = "본인", "없음"
        elif d.gaps:
            gaps = ", ".join(
                f"**{_span(g.start, g.end)} ({duration_text(g.minutes)})**" for g in d.gaps
            )
        else:
            gaps = "없음"
        table.append(f"| {_cell(d.short)} | {span} | {_cell(who)} | {gaps} | {d.check_short} |")
    parts.append("\n".join(table))
    need = sum(d.need_minutes for d in done)
    conf = sum(d.confirmed_minutes for d in done)
    unavailable = list(dict.fromkeys(f"{d.short} {_cell(u.person)}" for d in done for u in d.unavailable))
    check = [f"검산 합계: 필요 {need}분 = 확정 {conf}분 + 빈칸 {gap_total}분"]
    if unavailable:
        check.append("불가: " + ", ".join(unavailable))
    parts.append("\n".join(check))

    parts.extend(_message_blocks(done, with_day=True))
    footer = _footer(days)
    if footer:
        parts.append("\n".join(footer))
    return "\n\n".join(parts)


def render(days: list[DayResult], period: str | None = None) -> str:
    done = [d for d in days if not d.skipped_reason]
    if not done:
        return render_nothing(days, period)
    if len(days) == 1:
        return render_day(done[0])
    return render_week(days, period)
