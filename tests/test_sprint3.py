"""SPRINT 3 화면 흐름 — 알림(UC6) · 마감 달력(UC5 대안 3) · 미열람 비율(UC7)을 실제 서버와 모의 게시판·모의 디스코드로.

알림은 이 서버의 모의 디스코드(/mock/discord/이름)로 보낸다. 실제 디스코드로는 보내지 않는다.
오늘은 2026-11-16, 프로필은 소프트웨어공학과 2학년 재학 → 지원 가능 4건 (멘토링 D-1, 해커톤 D-2, 단기연수 D-4, 교환학생 D-9).
"""

import re

import pytest
import requests
from conftest import BASE

S3_ID, S3_PW = "s3-user", "S3-user-pw-2026"


@pytest.fixture
def s3(server, monkeypatch):
    """시연 초기화 → 모의 게시판 3곳 등록 → 수집. 로그인한 세션과 계정 번호."""
    from app import config
    from app.demo import mock_discord, seed
    from app.pd.collect.collect_ctl import collector
    from app.pd.source import source, subscription
    from app.pd.user import account, channel, profile

    monkeypatch.setattr(config, "NOTIFY_RETRY_DELAY_SEC", 0)
    seed.reset_demo_data()
    collector.reset_last_run()
    mock_discord.reset()
    account.set_password(S3_ID, S3_PW)
    aid = account.match(S3_ID, S3_PW)
    channel.remove(aid)
    profile.save(aid, "경상국립대학교", "소프트웨어공학과", 2, "재학")
    for src in source.all():
        if src["kind"] == "mock":
            subscription.save(aid, src["id"])
    collector.start()
    s = requests.Session()
    s.post(BASE + "/login", data={"login_id": S3_ID, "password": S3_PW})
    return s, aid


def _titles(message):
    return re.findall(r"\*\*D-\S+\*\* (.+)", message)


def test_notify_end_to_end(s3):
    """UC6 정상: 채널 저장 → 테스트 메시지 → 알림 발송(마감 3일 이내·안 연 2건, 마감 순) → 다시 돌려도 중복 없음."""
    from app.demo import mock_discord
    from app.pd.notify.notify_ctl import alerter

    s, aid = s3
    r = s.post(BASE + "/notify/channel", data={"address": "https://example.com/hook"})
    assert "디스코드 웹훅 주소가 아니에요" in r.text
    r = s.post(BASE + "/notify/channel", data={"address": BASE + "/mock/discord/s3"})
    assert r.url.endswith("/notify?msg=saved") and "/mock/discord/" in r.text
    s.post(BASE + "/notify/test")
    assert "알림 채널 연결 확인" in mock_discord.messages[-1]["content"]

    alerter.start()  # 알림 스케줄러가 하는 일
    msg = mock_discord.messages[-1]["content"]
    assert _titles(msg) == ["소프트웨어공학과 전공 멘토링 멘티 모집", "2026 GNU SW 해커톤 참가자 모집"]
    assert "마감 임박 공고 2건" in msg
    n = len(mock_discord.messages)
    alerter.start()
    assert len(mock_discord.messages) == n  # 이미 보낸 공고는 다시 안 보냄
    page = s.get(BASE + "/notify").text
    assert page.count(">성공<") == 2


def test_viewed_notice_is_not_notified(s3):
    """UC6 정상 3: 상세를 연(열람 기록 있는) 공고는 알림에서 빠진다."""
    from app.demo import mock_discord
    from app.pd.notice import query_ctl
    from app.pd.notify.notify_ctl import alerter

    s, aid = s3
    s.post(BASE + "/notify/channel", data={"address": BASE + "/mock/discord/s3"})
    mentoring = next(
        i["notice"]["id"] for i in query_ctl.request_list(aid)["items"] if "멘토링" in i["notice"]["title"]
    )
    s.get(BASE + f"/notices/{mentoring}")  # 열람
    alerter.start()
    assert _titles(mock_discord.messages[-1]["content"]) == ["2026 GNU SW 해커톤 참가자 모집"]


def test_failure_retries_and_records(s3):
    """UC6 예외 1·2: 발송 실패 주소(모의 fail) → 처음 + 3회 재발송 실패 → 실패 기록, 화면에 '실패'."""
    from app.pd.notify import send_log
    from app.pd.notify.notify_ctl import alerter

    s, aid = s3
    s.post(BASE + "/notify/channel", data={"address": BASE + "/mock/discord/fail"})
    r = alerter.start()["result"]
    mine = next(x for x in r if x["account_id"] == aid)
    assert mine["ok"] is False and mine["retry"] == 3
    assert {row["result"] for row in send_log.recent(aid)} == {"실패"}
    assert ">실패<" in s.get(BASE + "/notify").text


def test_alert_link_login_then_detail(s3):
    """UI 6-1: 알림 링크(상세)로 들어왔는데 로그인이 안 돼 있으면 로그인 화면을 거쳐 그 상세로 간다."""
    from app.pd.notice import query_ctl

    _, aid = s3
    nid = query_ctl.request_list(aid)["items"][0]["notice"]["id"]
    fresh = requests.Session()
    r = fresh.get(BASE + f"/notices/{nid}?back=alert")
    assert "/login?next=" in r.url and "로그인하면 보던 화면으로" in r.text
    r = fresh.post(BASE + "/login", data={"login_id": S3_ID, "password": S3_PW, "next": f"/notices/{nid}?back=alert"})
    assert r.url.endswith(f"/notices/{nid}?back=alert") and "알림 ›" in r.text
    r = fresh.post(BASE + "/login", data={"login_id": S3_ID, "password": S3_PW, "next": "//evil.example/x"})
    assert r.url.startswith(BASE) and "evil" not in r.url  # 다른 사이트로는 보내지 않음


def test_calendar_page(s3):
    """UC5 대안 3: 달력에 지원 가능 4건이 마감일 칸에, 3일 이내는 강조, 누르면 상세."""
    s, _ = s3
    page = s.get(BASE + "/calendar").text
    assert "2026년 11월" in page and page.count('class="cal-item') == 4
    assert page.count("cal-item  hot") + page.count("cal-item hot") == 2  # D-1 멘토링, D-2 해커톤
    assert "?back=calendar" in page
    dec = s.get(BASE + "/calendar?month=2026-12").text
    assert "2026년 12월" in dec and 'class="cal-item' not in dec


def test_unread_page_admin_only(s3):
    """UC7: 운영자만 볼 수 있다. 기준일을 11-30으로 옮기면 지원 가능 4건이 모두 미열람 → 100%, 목표 미달성.
    3건을 열면 4건 중 1건 미열람 → 25.0%. 참고 값(확인 필요 2건 포함)은 6건 중 3건 → 50.0%."""
    from app import config
    from app.pd.notice import query_ctl

    s, aid = s3
    assert s.get(BASE + "/stats").status_code == 403  # 일반 계정
    demo = requests.Session()
    demo.post(BASE + "/login", data={"login_id": config.DEMO_ID, "password": config.DEMO_PASSWORD})
    page = demo.get(BASE + "/stats?base=2026-11-30").text
    assert "예상치" in page and "100.0%" in page and "목표 미달성" in page
    for i in query_ctl.request_list(aid)["items"][:3]:
        s.get(BASE + f"/notices/{i['notice']['id']}")
    page = demo.get(BASE + "/stats?base=2026-11-30").text
    assert "25.0%" in page and "4건 중 미열람 1건" in page and "50.0%" in page and "6건 중 미열람 3건" in page
    assert "미열람 비율" in demo.get(BASE + "/notices").text  # 운영자 메뉴


def test_demo_reset_clears_notify_log_keeps_channel(s3):
    """시연 초기화: 발송 기록은 지우고 알림 채널은 남긴다 (계정 설정이라서)."""
    from app.pd.notify import send_log
    from app.pd.notify.notify_ctl import alerter
    from app.pd.user import channel

    s, aid = s3
    s.post(BASE + "/notify/channel", data={"address": BASE + "/mock/discord/s3"})
    alerter.start()
    assert send_log.recent(aid)
    s.post(BASE + "/demo/reset")
    assert send_log.recent(aid) == [] and channel.find(aid) is not None
