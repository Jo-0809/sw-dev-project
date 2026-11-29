"""단위 테스트 — app/pd/notice/unread_ctl.py (미열람 집계 제어, US-11 · UC7)

기법: 동치 분할 + 경계값
  열람 상태   {마감 전 열람, 마감 뒤 열람, 안 열람}
  마감        {기준 시각 전(집계), 기준 시각 뒤(마감 전, 참고), 마감일 없음(제외)}
  판정        {지원 가능, 확인 필요, 지원 불가(제외)}
              확인 필요는 설정 UNREAD_INCLUDE_CHECK 에 따라: 0(기본, 중간발표·백로그 #14) 목표 지표에서 빼고 참고 값에만,
              1(README 1장) 목표 지표 분모에 넣음
  목표 경계   미열람 비율 20% 이하 → 달성 (20.0%는 달성, 40.0%는 미달성)
오늘은 2026-11-16 (tests/conftest.py DEMO_TODAY).
"""

from datetime import date

import pytest

from app.pd.notice import notice, unread_ctl


def test_no_data(unit_db):
    """UT-U-01 프로필이 하나도 없으면 분모 0 → 비율 없음, 달성 여부 없음."""
    r = unread_ctl.aggregate()
    assert r["possible"]["total"] == 0 and r["possible"]["ratio"] is None and r["possible"]["achieved"] is None


def test_viewed_before_deadline_is_read(world):
    """UT-U-02 마감 전에 연 공고는 열람, 안 연 공고는 미열람 (계정 A·B 두 쌍)."""
    nid = world.notice("2026-11-15 18:00")
    world.view(world.a, nid, "2026-11-14T10:00:00")
    p = unread_ctl.aggregate()["possible"]
    assert (p["total"], p["viewed"], p["unread"], p["late"]) == (2, 1, 1, 0)
    assert p["ratio"] == 0.5 and p["achieved"] is False


def test_viewed_after_deadline_counts_as_unread(world):
    """UT-U-03 마감 뒤에 연 것은 미열람으로 세고 '마감 뒤 열람'에 따로 센다."""
    nid = world.notice("2026-11-15 18:00")
    world.view(world.a, nid, "2026-11-15T18:01:00")
    world.view(world.b, nid, "2026-11-15T18:00:00")  # 마감 시각과 같으면 마감 전 열람 (경계)
    p = unread_ctl.aggregate()["possible"]
    assert (p["unread"], p["late"], p["viewed"]) == (1, 1, 1)


def test_open_notices_and_projection(world):
    """UT-U-04 마감 전 공고는 오늘 기준에서 빠지고(참고 값), 기준일을 뒤로 옮기면 예상치로 들어간다."""
    world.notice("2026-11-20 18:00")
    today = unread_ctl.aggregate()
    assert today["target"]["total"] == 0 and today["open"]["total"] == 2 and not today["projection"]
    later = unread_ctl.aggregate(date(2026, 11, 30))
    assert later["possible"]["total"] == 2 and later["possible"]["unread"] == 2 and later["projection"]


def test_verdict_classes_and_undated(world):
    """UT-U-05 기본 설정: 목표 지표는 지원 가능만, 확인 필요는 참고 값('확인 필요 포함')에만. 지원 불가는 빼고, 마감일 없는 공고는 개수만."""
    world.notice("2026-11-15")  # 지원 가능 (날짜만 → 그날 끝)
    world.notice("2026-11-15", status=notice.CHECK)  # 확인 필요
    world.notice("2026-11-15", grade="4학년")  # 지원 불가 (2학년 프로필)
    world.notice(None)  # 지원 가능인데 마감일 없음
    r = unread_ctl.aggregate()
    assert r["include_check"] is False and r["target"] == r["possible"] and r["reference"] == r["with_check"]
    assert r["possible"]["total"] == 2 and r["with_check"]["total"] == 4 and r["undated"] == 2


def test_per_notice_rows(world):
    """UT-U-06 공지별 행: 대상 계정 수와 마감 전 열람 수 (계정별 값은 내지 않음)."""
    nid = world.notice("2026-11-14 12:00", title="해커톤")
    world.view(world.b, nid, "2026-11-13T09:00:00")
    (row,) = unread_ctl.aggregate()["notices"]
    assert (row["notice"]["title"], row["targets"], row["viewed"]) == ("해커톤", 2, 1)


@pytest.mark.parametrize(
    "unread_pairs, achieved",
    [(0, True), (1, True), (2, False)],  # 5쌍 중 미열람 0(0%) · 1(20%) · 2(40%)
    ids=["UT-U-07", "UT-U-08", "UT-U-09"],
)
def test_goal_boundary(world, unread_pairs, achieved):
    """목표 경계: 5쌍 중 미열람 0(0%) · 1(20.0%, 달성) · 2(40.0%, 미달성).
    공고 3건 × 계정 2개 = 6쌍에서 계정 B의 공고 1건은 지원 불가로 빼서 5쌍을 만든다."""
    ids = [world.notice("2026-11-15 18:00") for _ in range(2)]
    ids.append(world.notice("2026-11-15 18:00", grade="2학년"))
    from app.pd.user import profile

    profile.save(world.b, "경상국립대학교", "소프트웨어공학과", 3, "재학")  # B는 3학년 → 세 번째 공고 지원 불가
    pairs = [(world.a, ids[0]), (world.a, ids[1]), (world.a, ids[2]), (world.b, ids[0]), (world.b, ids[1])]
    for aid, nid in pairs[unread_pairs:]:
        world.view(aid, nid, "2026-11-14T09:00:00")
    p = unread_ctl.aggregate()["target"]
    assert p["total"] == 5 and p["unread"] == unread_pairs and p["achieved"] is achieved


def test_include_check_setting(world, monkeypatch):
    """UT-U-10 UNREAD_INCLUDE_CHECK=1 (README 1장): 확인 필요도 목표 지표 분모에, '지원 가능만'은 참고 값으로."""
    from app import config

    monkeypatch.setattr(config, "UNREAD_INCLUDE_CHECK", True)
    world.notice("2026-11-15")
    chk = world.notice("2026-11-15", status=notice.CHECK)
    world.view(world.a, chk, "2026-11-14T09:00:00")
    r = unread_ctl.aggregate()
    assert r["include_check"] and r["target"] == r["with_check"] and r["reference"] == r["possible"]
    assert (r["target"]["total"], r["target"]["unread"]) == (4, 3) and (
        r["possible"]["total"],
        r["possible"]["unread"],
    ) == (2, 2)
