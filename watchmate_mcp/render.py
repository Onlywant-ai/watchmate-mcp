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
    text = " ".join(slot.person.split())
    if slot.timed:
        text += f" {_span(slot.start, slot.end)}"
    if slot.note:
        text += f' "{_short_note(slot.note)}"'
    return text


def _time_line(day: DayResult) -> str:
    text = f"하원 {hhmm(day.pickup)} → 본인 도착 {hhmm(day.arrival)}"
    return f"{text} ({day.arrival_basis})" if day.arrival_basis else text


def _people_lines(days: list[DayResult], with_day: bool) -> list[str]:
    """표에 세지 않은 사람들. 표를 짧게 두려고 표 아래에 상태별로 한 줄씩 쓴다."""
    groups: dict[str, list[str]] = {"대기": [], "확정 후보": [], "불가": []}
    for d in days:
        pre = f"{d.short} " if with_day else ""
        for w in d.pending:
            key = "확정 후보" if w.status == STATUS_CANDIDATE else "대기"
            groups[key].append(pre + _waiting_label(w))
        groups["불가"] += [pre + _cell(u.person) for u in d.unavailable]
    return [f"{k}: " + ", ".join(dict.fromkeys(v)) for k, v in groups.items() if v]


def _rows(day: DayResult) -> list[tuple[str, str]]:
    """(시간, 맡는 사람) 줄. 교대 근무 앱처럼 빈칸도 같은 목록의 한 줄로 넣는다."""
    if day.need_minutes == 0:
        return [(hhmm(day.pickup), "본인")]
    rows = [(c.start, c.end, _span(c.start, c.end), _cell(c.person)) for c in day.confirmed]
    rows += [
        (g.start, g.end, f"**{_span(g.start, g.end)}**", f"**빈칸 {duration_text(g.minutes)}**")
        for g in day.gaps
    ]
    return [(when, who) for _, _, when, who in sorted(rows, key=lambda row: row[:2])]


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

    parts[0] += "\n" + _time_line(day)
    table = ["| 시간 | 맡는 사람 |", "|---|---|"]
    table += [f"| {when} | {who} |" for when, who in _rows(day)]
    parts.append("\n".join(table))
    parts.append("\n".join([*_people_lines([day], with_day=False), f"검산: {day.check_text}"]))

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

    # 하원·도착 시각은 제목 아래에 한 번만 쓴다. 요일마다 다르면 같은 요일끼리 묶는다
    times: dict[str, list[str]] = {}
    for d in done:
        times.setdefault(_time_line(d), []).append(d.short)
    for text, names in times.items():
        parts[0] += "\n" + (text if len(times) == 1 else f"{'·'.join(names)} {text}")

    table = ["| 요일 | 시간 | 맡는 사람 |", "|---|---|---|"]
    for d in done:
        for i, (when, who) in enumerate(_rows(d)):
            table.append(f"| {'' if i else _cell(d.short)} | {when} | {who} |")
    parts.append("\n".join(table))
    need = sum(d.need_minutes for d in done)
    conf = sum(d.confirmed_minutes for d in done)
    parts.append("\n".join([
        *_people_lines(done, with_day=True),
        f"검산 합계: 필요 {need}분 = 확정 {conf}분 + 빈칸 {gap_total}분",
    ]))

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
