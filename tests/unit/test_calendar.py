"""단위 테스트 — app/pd/notice/query_ctl.py 의 request_calendar (마감 달력, US-09 · UC5 대안 3)

기법: 동치 분할 + 경계값
  판정        지원 가능(표시) · 지원 불가(표시 안 함) · 확인 필요(표시 안 함)
  마감        이번 달 · 다음 달 · 지난 날(흐리게 표시) · 마감일 없음(칸 없이 개수만)
  달 경계     12월 → 다음 달 1월(해 바뀜), 1월 → 이전 달 12월
오늘은 2026-11-16 (월).
"""

from datetime import date

from app.pd.notice import notice, query_ctl


def _cell(data, d):
    return next(c for week in data["weeks"] for c in week if c["date"] == d)


def test_month_grid_and_items(world):
    """UT-C-01 이번 달 달력: 월요일 시작, 오늘 표시, 지원 가능 공고만 마감일 칸에, 마감 가까운 순."""
    w = world
    w.notice("2026-11-18 18:00", title="B 공고")
    w.notice("2026-11-18 09:00", title="A 공고")
    w.notice("2026-11-18 12:00", grade="4학년", title="지원 불가")
    w.notice("2026-11-18 12:00", status=notice.CHECK, title="확인 필요")
    data = query_ctl.request_calendar(w.a)
    assert (data["year"], data["month"]) == (2026, 11)
    assert data["weeks"][0][0]["date"] == date(2026, 10, 26)  # 11월 1일(일)이 든 주의 월요일
    assert _cell(data, date(2026, 11, 16))["today"]
    assert [i["notice"]["title"] for i in _cell(data, date(2026, 11, 18))["items"]] == ["A 공고", "B 공고"]
    assert data["this_month"] == 2


def test_past_next_month_and_undated(world):
    """UT-C-02 지난 마감은 흐리게(expired), 다음 달 공고는 다음 달에, 마감일 없는 공고는 개수만."""
    w = world
    w.notice("2026-11-10 18:00", title="지난 공고")
    w.notice("2026-12-02 18:00", title="12월 공고")
    w.notice(None, title="마감 모름")
    nov = query_ctl.request_calendar(w.a)
    (past,) = _cell(nov, date(2026, 11, 10))["items"]
    assert past["expired"] and nov["undated"] == 1 and nov["this_month"] == 1
    assert _cell(nov, date(2026, 12, 2))["in_month"] is False  # 11월 달력 끝 주에 보이는 12월 칸
    dec = query_ctl.request_calendar(w.a, 2026, 12)
    assert [i["notice"]["title"] for i in _cell(dec, date(2026, 12, 2))["items"]] == ["12월 공고"]
    assert dec["this_month"] == 1


def test_month_wrap(world):
    """UT-C-03 12월의 다음 달은 다음 해 1월, 1월의 이전 달은 전해 12월."""
    assert query_ctl.request_calendar(world.a, 2026, 12)["next"] == "2027-01"
    assert query_ctl.request_calendar(world.a, 2027, 1)["prev"] == "2026-12"


def test_no_profile(unit_db):
    """UT-C-04 프로필이 없으면 빈 달력 (화면은 프로필 입력으로 보냄, UC5 예외 1)."""
    from app.pd.user import account

    account.create("np", "pw-np-1234")
    data = query_ctl.request_calendar(account.match("np", "pw-np-1234"))
    assert data["profile"] is None and all(not c["items"] for wk in data["weeks"] for c in wk)
