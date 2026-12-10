import random

import pytest

from watchmate_mcp.render import render
from watchmate_mcp.timecalc import (
    InputError,
    compute_day,
    duration_text,
    kor_time,
    spoken_span,
    spoken_time,
    parse_time,
)


def slot(person, status, start=None, end=None, note=None):
    return {"person": person, "status": status, "start": start, "end": end, "note": note}


def gap_tuples(day):
    return [(g.start, g.end) for g in day.gaps]


# ---------- 시각 읽기 ----------

@pytest.mark.parametrize(
    "text, minutes, guessed",
    [
        ("15:30", 930, False),
        ("4:30", 990, True),       # 오전·오후 없는 4시 → 오후
        ("04:30", 270, False),     # 앞자리 0은 그대로
        ("16시", 960, False),
        ("16시 30분", 990, False),
        ("4시 반", 990, True),
        ("4시반", 990, True),
        ("오후 4시", 960, False),
        ("오전 9시", 540, False),
        ("12시", 720, False),
        ("오전 12시", 0, False),
        ("24:00", 1440, False),
        ("10시", 600, False),      # 10시 이상은 그대로
    ],
)
def test_parse_time(text, minutes, guessed):
    value, note = parse_time(text)
    assert value == minutes
    assert (note is not None) == guessed


@pytest.mark.parametrize("text", ["", "abc", "25:00", "16:75", "열여섯시"])
def test_parse_time_rejects(text):
    with pytest.raises(InputError):
        parse_time(text)


def test_formatting():
    assert kor_time(960) == "16시"
    assert kor_time(970) == "16시 10분"
    assert duration_text(20) == "20분"
    assert duration_text(60) == "1시간"
    assert duration_text(90) == "1시간 30분"


# ---------- test-scenarios.md 의 시나리오 ----------

def test_1a_all_confirmed():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:10"),
        slot("나 보호자", "확정", "16:10", "16:30"),
    ])
    assert d.gaps == []
    assert d.check_text == "필요 60분 = 확정 60분 + 빈칸 0분"


def test_1b_demo_pending_makes_gap():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:10"),
        slot("나 보호자", "대기", "16:10", "16:30", "아마 갈 수 있어"),
    ])
    assert gap_tuples(d) == [(970, 990)]
    g = d.gaps[0]
    assert (g.recipient, g.request_type) == ("가 보호자", "더 맡기")
    assert g.message == "혹시 오후 4시 10분부터 20분만 더 맡아주실 수 있을까요?"
    assert d.check_text == "필요 60분 = 확정 40분 + 빈칸 20분"
    md = render([d])
    assert "**화요일 하원 시간표** · 빈칸 1곳, 20분" in md
    assert "하원 15:30 → 본인 도착 16:30" in md
    assert "| 15:30-16:10 | 가 보호자 |\n| **16:10-16:30** | **빈칸 20분** |" in md
    assert "대기: 나 보호자 16:10-16:30 \"아마 갈 수 있어\"" in md
    assert "> 혹시 오후 4시 10분부터 20분만 더 맡아주실 수 있을까요?" in md
    assert "~" not in md


def test_2_accept_without_times_is_confirmation_request():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "대기", note="응 갈게")])
    assert gap_tuples(d) == [(930, 990)]
    g = d.gaps[0]
    assert (g.recipient, g.request_type) == ("가 보호자", "확인하기")
    assert g.message == "혹시 오후 3시 반부터 4시 반까지 확실히 맡아주실 수 있을까요?"


def test_3a_vague_answer_stays_pending():
    d = compute_day("수", "15:30", "16:30", slots=[
        slot("할머니", "대기", "15:30", "16:30", "아마 될 거야"),
    ])
    assert d.gap_minutes == 60
    assert d.gaps[0].recipient == "할머니"
    assert d.gaps[0].request_type == "확인하기"


def test_3b_confirmed_covers_all():
    d = compute_day("수", "15:30", "16:30", slots=[slot("할머니", "확정", "15:30", "16:30")])
    assert d.gaps == []
    assert "빈칸 없음" in render([d])


def test_3c_candidate_not_counted():
    d = compute_day("수", "15:30", "16:30", slots=[
        slot("할머니", "확정 후보", "15:30", "16:30", "16시 30분까지 있을게"),
    ])
    assert d.gap_minutes == 60
    md = render([d])
    assert "확정 후보: 할머니 15:30-16:30" in md
    assert "할머니 답이 확실해지면" in md


def test_4_gap_before_first_caregiver_asks_to_come_early():
    d = compute_day("목", "15:30", "16:30", slots=[slot("가 보호자", "확정", "15:40", "16:30")])
    assert gap_tuples(d) == [(930, 940)]
    g = d.gaps[0]
    assert g.request_type == "일찍 오기"
    assert g.message == "혹시 원래보다 10분 일찍, 오후 3시 반까지 와주실 수 있을까요?"


def test_5_overlap_counts_union_once():
    d = compute_day("금", "15:30", "16:40", slots=[
        slot("가 보호자", "확정", "15:30", "16:20"),
        slot("나 보호자", "확정", "16:00", "16:40"),
    ])
    assert d.gaps == []
    assert d.confirmed_minutes == 70


def test_6_two_gaps_one_person_each():
    d = compute_day("월", "15:00", "18:00", slots=[
        slot("가 보호자", "확정", "15:00", "16:00"),
        slot("나 보호자", "확정", "16:30", "17:30"),
    ])
    assert gap_tuples(d) == [(960, 990), (1050, 1080)]
    assert [g.recipient for g in d.gaps] == ["가 보호자", "나 보호자"]
    assert [g.message for g in d.gaps] == [
        "혹시 오후 4시부터 30분만 더 맡아주실 수 있을까요?",
        "혹시 오후 5시 반부터 30분만 더 맡아주실 수 있을까요?",
    ]
    md = render([d])
    assert "빈칸 2곳, 총 1시간" in md
    assert "16:00-16:30 · 가 보호자에게 보낼 문장" in md


def test_7_travel_time_is_not_coverage():
    d = compute_day("화", "15:30", parent_free_at="16:00", travel_minutes=40, slots=[
        slot("가 보호자", "확정", "15:30", "16:30"),
    ])
    assert d.arrival == 1000
    assert gap_tuples(d) == [(990, 1000)]
    assert d.gaps[0].message == "혹시 오후 4시 반부터 10분만 더 맡아주실 수 있을까요?"
    assert "16:00 출발 + 40분" in render([d])


def test_8_schedule_end_plus_travel():
    d = compute_day("목", "15:30", parent_free_at="17:00", travel_minutes=20, slots=[
        slot("가 보호자", "확정", "15:30", "17:00"),
    ])
    assert gap_tuples(d) == [(1020, 1040)]
    assert d.gaps[0].message == "혹시 오후 5시부터 20분만 더 맡아주실 수 있을까요?"
    assert d.check_text == "필요 110분 = 확정 90분 + 빈칸 20분"


def test_12_refusal_is_listed_and_never_recipient():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:00"),
        slot("다 보호자", "불가", note="그날은 못 가"),
    ])
    assert d.gaps[0].recipient == "가 보호자"
    assert "불가: 다 보호자" in render([d])


def test_13_hours_without_ampm_read_as_afternoon():
    d = compute_day("목", "4시", "5시 반", slots=[slot("가 보호자", "확정", "4시", "5시")])
    assert (d.pickup, d.arrival) == (960, 1050)
    assert gap_tuples(d) == [(1020, 1050)]
    assert d.notes  # 오후로 읽었다는 메모가 남는다


def test_14_parent_arrives_before_pickup():
    d = compute_day("금", "15:30", "15:20")
    assert d.need_minutes == 0 and d.gaps == []
    md = render([d])
    assert "빈칸 없음" in md and "직접 맡아요" in md


def test_10_week_summary():
    days = [compute_day(x, "15:30", "16:30", slots=[slot("할머니", "확정", "15:30", "16:30")]) for x in "월수금"]
    days.insert(1, compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:10"),
        slot("나 보호자", "대기", "16:10", "16:30", "아마 갈 수 있어"),
    ]))
    days.insert(3, compute_day("목", "15:30", "16:30"))
    md = render(days, "다음 주")
    assert md.startswith("**다음 주 하원 시간표** · 빈칸 2곳, 총 1시간 20분")
    assert "하원 15:30 → 본인 도착 16:30" in md
    assert "| 월 | 15:30-16:30 | 할머니 |" in md
    assert "| 목 | **15:30-16:30** | **빈칸 1시간** |" in md
    assert "| 화 | 15:30-16:10 | 가 보호자 |\n|  | **16:10-16:30** | **빈칸 20분** |" in md
    assert "대기: 화 나 보호자 16:10-16:30 \"아마 갈 수 있어\"" in md
    assert "검산 합계: 필요 300분 = 확정 220분 + 빈칸 80분" in md
    assert "목 15:30-16:30 · 받는 사람을 골라 주세요" in md
    assert "화 16:10-16:30 · 가 보호자에게 보낼 문장" in md


def test_15_per_day_pickup_override():
    days = [compute_day(x, "15:30", "16:30", slots=[slot("할머니", "확정", "15:30", "16:30")]) for x in "월화수금"]
    days.insert(3, compute_day("목", "14:00", "16:30", slots=[slot("할머니", "확정", "15:30", "16:30")]))
    thu = days[3]
    assert gap_tuples(thu) == [(840, 930)]
    assert thu.gaps[0].message == "혹시 원래보다 1시간 30분 일찍, 오후 2시까지 와주실 수 있을까요?"
    assert "빈칸 1곳, 총 1시간 30분" in render(days)


# ---------- GPT 검토에서 나온 경계 사례 ----------

def test_unavailable_neighbour_is_skipped():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:00"),
        slot("가 보호자", "불가", "16:00", "16:30", "4시 이후는 안 돼"),
        slot("나 보호자", "확정", "16:30", "17:00"),
    ])
    # 가는 그 시간 불가라 빠지고, 도착 시각에 시작하는 나 보호자에게 일찍 와 달라고 한다
    assert (d.gaps[0].recipient, d.gaps[0].request_type) == ("나 보호자", "일찍 오기")


def test_one_minute_gap():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "확정", "15:30", "16:29")])
    assert gap_tuples(d) == [(989, 990)]
    assert d.gaps[0].message == "혹시 오후 4시 29분부터 1분만 더 맡아주실 수 있을까요?"


def test_confirmed_slot_is_clipped_to_need():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "확정", "14:00", "18:00")])
    assert d.gaps == [] and d.confirmed_minutes == 60


def test_overnight_window():
    d = compute_day("토", "23:50", "00:10", slots=[slot("가 보호자", "확정", "23:50", "00:00")])
    assert d.need_minutes == 20
    assert gap_tuples(d) == [(1440, 1450)]


def test_confirmed_without_times_counts_as_pending():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "확정")])
    assert d.gap_minutes == 60
    assert any("대기로 셈" in n for n in d.notes)


def test_missing_pickup_is_skipped_not_guessed():
    d = compute_day("목", None, "16:30")
    assert d.skipped_reason
    md = render([d, compute_day("금", "15:30", "16:30")])
    assert "목요일: 하원 시각이 없어 계산하지 않았어요" in md


def test_long_gap_uses_hours():
    d = compute_day("화", "13:00", "18:00")
    assert "빈칸 5시간" in render([d])


def test_pipe_in_name_does_not_break_table():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가|보호자", "확정", "15:30", "16:00")])
    assert "가\\|보호자" in render([d])


def test_random_check_always_balances():
    rng = random.Random(7)
    statuses = ["확정", "대기", "확정 후보", "불가"]
    for _ in range(500):
        p = rng.randrange(13 * 60, 17 * 60, 5)
        a = p + rng.randrange(0, 240, 5)
        slots = []
        for i in range(rng.randrange(0, 5)):
            s = rng.randrange(12 * 60, 19 * 60, 5)
            e = s + rng.randrange(5, 180, 5)
            slots.append(slot(f"p{i}", rng.choice(statuses), f"{s // 60}:{s % 60:02d}", f"{e // 60}:{e % 60:02d}"))
        d = compute_day("화", f"{p // 60}:{p % 60:02d}", f"{a // 60}:{a % 60:02d}", slots=slots)
        assert d.check_ok
        covered = set()
        for s, e in d.merged:
            covered.update(range(s, e))
        holes = set()
        for g in d.gaps:
            holes.update(range(g.start, g.end))
        assert not covered & holes
        assert covered | holes == set(range(p, max(p, a)))


# ---------- Codex 코드 리뷰에서 나온 회귀 테스트 ----------

def test_refusal_after_confirmation_reopens_gap():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:30"),
        slot("가 보호자", "불가", note="미안, 그날 안 돼"),
    ])
    assert d.gap_minutes == 60 and d.confirmed_minutes == 0
    assert d.gaps[0].recipient is None


def test_partial_refusal_after_confirmation():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:30"),
        slot("가 보호자", "불가", "16:00", "16:30", "4시까지만 돼"),
    ])
    assert gap_tuples(d) == [(960, 990)]
    assert d.gaps[0].recipient is None  # 가는 그 시간 불가


def test_confirmation_after_refusal_wins():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "불가"),
        slot("가 보호자", "확정", "15:30", "16:30"),
    ])
    assert d.gaps == [] and d.unavailable == []


def test_later_answer_overrides_same_time():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:30", "16:30"),
        slot("가 보호자", "대기", "16:00", "16:30", "4시 이후는 모르겠어"),
    ])
    assert gap_tuples(d) == [(960, 990)]
    # 가 보호자는 16:00까지 확정이라 아이와 함께 있으니 규칙 1(더 맡기)이 먼저다
    assert (d.gaps[0].recipient, d.gaps[0].request_type) == ("가 보호자", "더 맡기")
    assert d.gaps[0].pending_people[0].note == "4시 이후는 모르겠어"


def test_week_with_different_times_groups_days():
    md = render([
        compute_day("월", "15:30", "16:30", slots=[slot("할머니", "확정", "15:30", "16:30")]),
        compute_day("목", "14:00", "16:30", slots=[slot("다 보호자", "불가")]),
    ])
    assert "월 하원 15:30 → 본인 도착 16:30\n목 하원 14:00 → 본인 도착 16:30" in md
    assert "| 목 | **14:00-16:30** | **빈칸 2시간 30분** |" in md
    assert "불가: 목 다 보호자" in md


def test_missing_travel_time_is_not_guessed():
    d = compute_day("화", "15:30", parent_free_at="15:30")
    assert d.skipped_reason and "이동 시간" in d.skipped_reason
    md = render([d])
    assert "계산할 수 없어요" in md and "이동 시간" in md


def test_midnight_words():
    assert parse_time("밤 12시")[0] == 1440
    assert parse_time("낮 12시")[0] == 720
    d = compute_day("토", "23:30", "밤 12시")
    assert d.need_minutes == 30


def test_twelve_hours_earlier_arrival_asks_instead_of_guessing():
    d = compute_day("화", "18:00", "06:00")
    assert d.skipped_reason and "오전·오후" in d.skipped_reason
    d = compute_day("화", "15:30", "09:00")
    assert d.skipped_reason


def test_all_days_skipped_is_not_reported_as_no_gap():
    md = render([compute_day("화", None, None), compute_day("수", "15:30", None)], "다음 주")
    assert "빈칸 없음" not in md
    assert "**다음 주 하원 시간표** · 계산할 수 없어요" in md
    assert "다시 보내 주세요" in md


def test_half_timed_pending_uses_its_real_window():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "대기", start="17:00", note="5시부터는 돼"),
        slot("나 보호자", "대기", "15:30", "16:00", "아마"),
    ])
    assert gap_tuples(d) == [(930, 990)]
    assert d.gaps[0].recipient == "나 보호자"
    assert d.gaps[0].request_type == "새로 맡기"


def test_half_timed_confirmed_is_not_counted():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "확정", end="16:00")])
    assert d.confirmed_minutes == 0
    assert d.gaps[0].request_type == "확인하기" or d.gaps[0].recipient == "가 보호자"


def test_confirmed_ending_at_pickup_is_extend_candidate():
    d = compute_day("화", "15:30", "16:30", slots=[
        slot("가 보호자", "확정", "15:00", "15:30"),
        slot("나 보호자", "대기", "15:30", "16:30"),
    ])
    assert (d.gaps[0].recipient, d.gaps[0].request_type) == ("가 보호자", "더 맡기")


def test_note_with_line_breaks_does_not_split_rows():
    note = '음' + chr(13) + chr(10) + '아마' + chr(13) + '될 듯'
    d = compute_day('화', '15:30', '16:30', slots=[slot('가 보호자', '대기', '15:30', '16:30', note)])
    md = render([d])
    table = [line for line in md.splitlines() if line.startswith('|')]
    assert len(table) == 3  # 머리, 구분선, 빈칸
    assert '대기: 가 보호자 15:30-16:30 "음 아마 될 듯"' in md.splitlines()
    assert chr(13) not in md


def test_long_note_is_shortened():
    d = compute_day("화", "15:30", "16:30", slots=[slot("가 보호자", "대기", "15:30", "16:30", "가" * 80)])
    assert "가" * 40 not in render([d])


def test_spoken_time_for_family_messages():
    assert spoken_time(960) == "오후 4시"
    assert spoken_time(990) == "오후 4시 반"
    assert spoken_time(970) == "오후 4시 10분"
    assert spoken_time(540) == "오전 9시"
    assert spoken_time(720) == "낮 12시"
    assert spoken_time(0) == "밤 12시"
    assert spoken_time(1440) == "다음 날 밤 12시"
    assert spoken_span(930, 990) == "오후 3시 반부터 4시 반까지"
    assert spoken_span(690, 750) == "오전 11시 반부터 낮 12시 반까지"


def test_every_message_is_polite():
    d = compute_day("월", "13:00", "18:00", slots=[
        slot("가", "확정", "13:00", "14:00"),
        slot("나", "확정", "15:00", "16:00"),
        slot("다", "대기", "16:00", "17:00"),
    ])
    for g in d.gaps:
        assert g.message.endswith("주실 수 있을까요?"), g.message
        assert "줄 수 있나요" not in g.message
