"""하원 빈칸 계산.

부모가 확인한 담당(확정)만으로 하원부터 본인 도착까지를 덮어 보고,
아무도 맡지 않는 시간(빈칸)과 빈칸마다 한 사람에게 보낼 문장을 정한다.
상태 분류(확정/대기/확정 후보/불가)는 호출하는 쪽이 정해서 넘긴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

STATUS_CONFIRMED = "확정"
STATUS_PENDING = "대기"
STATUS_CANDIDATE = "확정 후보"
STATUS_UNAVAILABLE = "불가"

_STATUS_ALIASES = {
    "확정": STATUS_CONFIRMED,
    "confirmed": STATUS_CONFIRMED,
    "대기": STATUS_PENDING,
    "pending": STATUS_PENDING,
    "모호": STATUS_PENDING,
    "확정 후보": STATUS_CANDIDATE,
    "확정후보": STATUS_CANDIDATE,
    "후보": STATUS_CANDIDATE,
    "candidate": STATUS_CANDIDATE,
    "불가": STATUS_UNAVAILABLE,
    "거절": STATUS_UNAVAILABLE,
    "unavailable": STATUS_UNAVAILABLE,
}

DAY_FULL = {
    "월": "월요일",
    "화": "화요일",
    "수": "수요일",
    "목": "목요일",
    "금": "금요일",
    "토": "토요일",
    "일": "일요일",
}

# 오전·오후 표시가 없을 때 오후로 읽는 시(時). 하원 시간대라서 1시~9시는 오후로 본다.
PM_GUESS_HOURS = range(1, 10)
# 본인 도착이 하원보다 이만큼(분) 이내로 빠르면 "본인이 하원 전에 온다"로 본다.
EARLY_ARRIVAL_LIMIT = 120
# 끝 시각이 시작보다 이만큼(분) 넘게 빠르면 자정을 넘긴 것으로 본다.
OVERNIGHT_LIMIT = 720


class InputError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 입력 오류."""


def normalize_status(value: str) -> str:
    key = value.strip().lower()
    if key in _STATUS_ALIASES:
        return _STATUS_ALIASES[key]
    raise InputError(f"상태를 알 수 없어요: {value} (확정, 대기, 확정 후보, 불가 중 하나)")


def day_names(day: str) -> tuple[str, str]:
    """('화', '화요일')처럼 짧은 이름과 긴 이름을 돌려준다."""
    d = day.strip()
    if d in DAY_FULL:
        return d, DAY_FULL[d]
    if len(d) == 3 and d.endswith("요일") and d[0] in DAY_FULL:
        return d[0], d
    return d, d


_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")
_KOREAN = re.compile(r"^(오전|오후|낮|저녁|밤)?(\d{1,2})시(?:(반)|(\d{1,2})분?)?$")


def parse_time(text: str) -> tuple[int, str | None]:
    """시각 문자열을 자정부터 센 분으로 바꾼다. (분, 가정 메모)를 돌려준다.

    받는 형식: "15:30", "4:30", "16시", "16시 30분", "4시 반", "오후 4시", "밤 12시".
    오전·오후 표시가 없고 앞에 0이 없는 1시~9시는 오후로 읽고 메모를 남긴다.
    """
    raw = text.strip()
    s = raw.replace(" ", "")
    ampm: str | None = None
    leading_zero = False
    m = _HHMM.match(s)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        leading_zero = len(m.group(1)) == 2
    else:
        k = _KOREAN.match(s)
        if not k:
            raise InputError(f"시각을 읽지 못했어요: {raw}")
        ampm = k.group(1)
        hour = int(k.group(2))
        minute = 30 if k.group(3) else int(k.group(4) or 0)
    if minute >= 60 or hour > 24:
        raise InputError(f"시각을 읽지 못했어요: {raw}")

    note = None
    if ampm in ("저녁", "밤") and hour == 12:
        hour = 24  # 밤 12시 = 자정
    elif ampm in ("오후", "저녁", "밤") and hour < 12:
        hour += 12
    elif ampm == "낮" and 1 <= hour <= 6:
        hour += 12
    elif ampm == "오전" and hour == 12:
        hour = 0
    elif ampm is None and not leading_zero and hour in PM_GUESS_HOURS:
        hour += 12
        note = f"'{raw}' → {hour:02d}:{minute:02d}"

    if hour == 24 and minute == 0:
        return 1440, note
    if hour >= 24:
        raise InputError(f"시각을 읽지 못했어요: {raw}")
    return hour * 60 + minute, note


def hhmm(minutes: int) -> str:
    prefix = "다음 날 " if minutes >= 1440 else ""
    m = minutes % 1440
    return f"{prefix}{m // 60:02d}:{m % 60:02d}"


def kor_time(minutes: int) -> str:
    prefix = "다음 날 " if minutes >= 1440 else ""
    m = minutes % 1440
    h, mm = m // 60, m % 60
    return prefix + (f"{h}시" if mm == 0 else f"{h}시 {mm}분")


def spoken_time(minutes: int, with_ampm: bool = True) -> str:
    """가족에게 보내는 문장용 시각. 예: '오후 4시 10분', '오후 3시 반', '밤 12시'."""
    prefix = "다음 날 " if minutes >= 1440 else ""
    m = minutes % 1440
    h, mm = m // 60, m % 60
    if h == 0:
        ampm, h12 = "밤", 12
    elif h < 12:
        ampm, h12 = "오전", h
    elif h == 12:
        ampm, h12 = "낮", 12
    else:
        ampm, h12 = "오후", h - 12
    clock = f"{h12}시" if mm == 0 else (f"{h12}시 반" if mm == 30 else f"{h12}시 {mm}분")
    return prefix + (f"{ampm} {clock}" if with_ampm else clock)


def spoken_span(start: int, end: int) -> str:
    """'오후 3시 반부터 4시 반까지'처럼 같은 오전·오후는 한 번만 쓴다."""
    same_half = (start % 1440 >= 720) == (end % 1440 >= 720) and start // 1440 == end // 1440
    return f"{spoken_time(start)}부터 {spoken_time(end, with_ampm=not same_half)}까지"


def duration_text(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes}분"
    h, r = divmod(minutes, 60)
    return f"{h}시간" if r == 0 else f"{h}시간 {r}분"


@dataclass
class Slot:
    person: str
    status: str
    start: int | None = None
    end: int | None = None
    note: str | None = None

    @property
    def timed(self) -> bool:
        return self.start is not None and self.end is not None

    def overlaps(self, start: int, end: int) -> bool:
        if not self.timed:
            return True
        return self.start < end and start < self.end

    def overlap_minutes(self, start: int, end: int) -> int:
        if not self.timed:
            return end - start
        return max(0, min(self.end, end) - max(self.start, start))


@dataclass
class Gap:
    start: int
    end: int
    recipient: str | None
    request_type: str
    message: str
    pending_people: list[Slot] = field(default_factory=list)

    @property
    def minutes(self) -> int:
        return self.end - self.start


@dataclass
class DayResult:
    short: str
    full: str
    pickup: int | None = None
    arrival: int | None = None
    arrival_basis: str | None = None
    confirmed: list[Slot] = field(default_factory=list)       # 필요 구간 안으로 자른 확정
    confirmed_all: list[Slot] = field(default_factory=list)   # 자르기 전 확정 (받는 사람 고르기용)
    pending: list[Slot] = field(default_factory=list)
    unavailable: list[Slot] = field(default_factory=list)
    merged: list[tuple[int, int]] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    skipped_reason: str | None = None

    @property
    def need_minutes(self) -> int:
        if self.pickup is None or self.arrival is None:
            return 0
        return max(0, self.arrival - self.pickup)

    @property
    def confirmed_minutes(self) -> int:
        return sum(e - s for s, e in self.merged)

    @property
    def gap_minutes(self) -> int:
        return sum(g.minutes for g in self.gaps)

    @property
    def check_ok(self) -> bool:
        return self.need_minutes == self.confirmed_minutes + self.gap_minutes

    @property
    def check_text(self) -> str:
        return (
            f"필요 {self.need_minutes}분 = 확정 {self.confirmed_minutes}분"
            f" + 빈칸 {self.gap_minutes}분"
        )

    @property
    def check_short(self) -> str:
        return f"{self.need_minutes} = {self.confirmed_minutes} + {self.gap_minutes}"


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def subtract(need: tuple[int, int], covered: list[tuple[int, int]]) -> list[tuple[int, int]]:
    gaps = []
    cursor = need[0]
    for s, e in covered:
        if s > cursor:
            gaps.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < need[1]:
        gaps.append((cursor, need[1]))
    return gaps


def _fit_after(minutes: int, anchor: int) -> int:
    """자정을 넘긴 시각이면 하루(1440분)를 더해 anchor 뒤로 맞춘다."""
    if minutes < anchor and anchor - minutes > OVERNIGHT_LIMIT:
        return minutes + 1440
    return minutes


def _choose_recipient(day: DayResult, gs: int, ge: int) -> tuple[str | None, str, str]:
    length = ge - gs
    blocked = {u.person for u in day.unavailable if u.overlaps(gs, ge)}

    before = [c for c in day.confirmed_all if c.end == gs and c.person not in blocked]
    if before:
        who = max(before, key=lambda c: c.start).person
        return (
            who,
            "더 맡기",
            f"혹시 {spoken_time(gs)}부터 {duration_text(length)}만 더 맡아주실 수 있을까요?",
        )

    after = [c for c in day.confirmed_all if c.start == ge and c.person not in blocked]
    if after:
        who = min(after, key=lambda c: c.end).person
        return (
            who,
            "일찍 오기",
            f"혹시 원래보다 {duration_text(length)} 일찍, {spoken_time(gs)}까지 와주실 수 있을까요?",
        )

    waiting = [p for p in day.pending if p.overlaps(gs, ge) and p.person not in blocked]
    if waiting:
        best = max(waiting, key=lambda p: p.overlap_minutes(gs, ge))
        if best.overlap_minutes(gs, ge) >= length:
            return (
                best.person,
                "확인하기",
                f"혹시 {spoken_span(gs, ge)} 확실히 맡아주실 수 있을까요?",
            )
        return (
            best.person,
            "새로 맡기",
            f"혹시 {spoken_span(gs, ge)} {duration_text(length)}만 맡아주실 수 있을까요?",
        )

    return (
        None,
        "새로 맡기",
        f"혹시 {spoken_span(gs, ge)} {duration_text(length)}만 맡아주실 수 있을까요?",
    )


def _resolve_arrival(result: DayResult, p: int, parent_arrival, parent_free_at, travel_minutes):
    """본인 도착 시각(분)을 구한다. 정할 수 없으면 skipped_reason을 채우고 None."""
    if parent_arrival:
        a, note = parse_time(parent_arrival)
        if note:
            result.notes.append(note)
    elif parent_free_at:
        if travel_minutes is None:
            result.skipped_reason = "이동 시간을 몰라 본인 도착 시각을 정할 수 없어요"
            return None
        f, note = parse_time(parent_free_at)
        if note:
            result.notes.append(note)
        a = f + travel_minutes
        result.arrival_basis = f"{hhmm(f)} 출발 + {travel_minutes}분"
    else:
        result.skipped_reason = "본인 도착 시각이 없어 계산하지 않았어요"
        return None

    if a < p:
        early = p - a
        if early > OVERNIGHT_LIMIT:
            a += 1440
            result.notes.append(f"본인 도착을 {hhmm(a)}로 계산")
        elif early > EARLY_ARRIVAL_LIMIT:
            result.skipped_reason = (
                f"본인 도착({hhmm(a)})이 하원({hhmm(p)})보다 {duration_text(early)} 빨라요. "
                "오전·오후를 확인해 주세요"
            )
            return None
    return a


def _parse_slots(result: DayResult, slots: list[dict], p: int, a: int) -> list[Slot]:
    """입력 순서대로 읽고, 같은 사람의 나중 답이 앞의 답을 덮게 한다."""
    by_person: dict[str, list[Slot]] = {}
    for raw in slots:
        person = str(raw.get("person") or "").strip() or "이름 없음"
        try:
            status = normalize_status(str(raw.get("status") or ""))
        except InputError as exc:
            result.notes.append(f"{person}: {exc}")
            continue
        note = raw.get("note")
        slot = Slot(person=person, status=status, note=str(note).strip() if note else None)

        start_txt, end_txt = raw.get("start"), raw.get("end")
        try:
            s = parse_time(str(start_txt)) if start_txt else None
            e = parse_time(str(end_txt)) if end_txt else None
        except InputError as exc:
            result.notes.append(f"{person}: {exc}")
            continue
        for parsed in (s, e):
            if parsed and parsed[1]:
                result.notes.append(parsed[1])

        if s and e:
            start = _fit_after(s[0], p)
            end = _fit_after(e[0], start)
            if end <= start:
                result.notes.append(
                    f"{person}: 끝 시각이 시작 시각보다 빨라서 뺐어요 ({start_txt}-{end_txt})"
                )
                continue
            slot.start, slot.end = start, end
        elif s or e:
            # 한쪽 시각만 있으면 나머지는 필요 구간 끝으로 채운다. 확정으로는 세지 않는다.
            slot.start = _fit_after(s[0], p) if s else p
            slot.end = _fit_after(e[0], slot.start) if e else a
            if slot.end <= slot.start:
                result.notes.append(f"{person}: 하원부터 본인 도착 사이에 맡을 시간이 없어 뺐어요")
                continue
            if status == STATUS_CONFIRMED:
                slot.status = STATUS_PENDING
                result.notes.append(f"{person}: 시작과 끝이 다 있어야 확정이라 대기로 셈")

        if status == STATUS_CONFIRMED and not slot.timed:
            slot.status = STATUS_PENDING
            result.notes.append(f"{person}: 확정인데 시간이 없어 대기로 셈")

        earlier = by_person.setdefault(person, [])
        if slot.timed:
            kept: list[Slot] = []
            for prev in earlier:
                if not prev.timed:
                    continue  # 시간이 정해진 새 답이 오면 시간 없는 옛 답은 버린다
                if prev.end <= slot.start or slot.end <= prev.start:
                    kept.append(prev)
                    continue
                if prev.start < slot.start:
                    kept.append(replace(prev, end=slot.start))
                if slot.end < prev.end:
                    kept.append(replace(prev, start=slot.end))
            earlier[:] = kept
        elif slot.status == STATUS_UNAVAILABLE:
            earlier.clear()  # 하루 전체 거절은 앞의 답을 모두 덮는다
        earlier.append(slot)

    return [s for person_slots in by_person.values() for s in person_slots]


def compute_day(
    day: str,
    pickup: str | None,
    parent_arrival: str | None = None,
    parent_free_at: str | None = None,
    travel_minutes: int | None = None,
    slots: list[dict] | None = None,
) -> DayResult:
    short, full = day_names(day)
    result = DayResult(short=short, full=full)

    if not pickup:
        result.skipped_reason = "하원 시각이 없어 계산하지 않았어요"
        return result
    try:
        p, note = parse_time(pickup)
        if note:
            result.notes.append(note)
        result.pickup = p
        a = _resolve_arrival(result, p, parent_arrival, parent_free_at, travel_minutes)
    except InputError as exc:
        result.skipped_reason = str(exc)
        return result
    if a is None:
        return result
    result.arrival = a

    for slot in _parse_slots(result, slots or [], p, a):
        if slot.status == STATUS_CONFIRMED:
            result.confirmed_all.append(slot)
        elif slot.status == STATUS_UNAVAILABLE:
            result.unavailable.append(slot)
        else:
            result.pending.append(slot)

    if a <= p:
        return result

    clipped: list[Slot] = []
    for c in result.confirmed_all:
        s, e = max(c.start, p), min(c.end, a)
        if s < e:
            clipped.append(replace(c, start=s, end=e))
    result.confirmed = sorted(clipped, key=lambda c: (c.start, c.end))
    result.merged = merge_intervals([(c.start, c.end) for c in result.confirmed])

    for gs, ge in subtract((p, a), result.merged):
        who, kind, message = _choose_recipient(result, gs, ge)
        waiting = [w for w in result.pending if w.overlaps(gs, ge)]
        result.gaps.append(Gap(gs, ge, who, kind, message, waiting))

    if not result.check_ok:  # 계산 로직이 맞으면 일어나지 않는다
        raise AssertionError(f"검산 불일치: {result.check_text}")
    return result
