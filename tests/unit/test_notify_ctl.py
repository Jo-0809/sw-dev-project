"""단위 테스트 — app/pd/notify/notify_ctl.py (알림 제어, UC6) · app/pd/external/notifier.py (알림 발송 연결)

기법: 동치 분할 + 경계값 + 스텁
  알림 발송 연결(notifier.send)을 스텁으로 바꿔 보낸 메시지와 결과를 기록한다. 실제 디스코드로는 보내지 않는다.
  마감까지 남은 날  D-day · D-3(경계, 보냄) · D-4(경계 밖, 안 보냄) · 이미 마감(안 보냄)
  열람·발송 상태    안 열고 안 보냄(보냄) · 열람함(안 보냄) · 이미 보냄(안 보냄) · 보냈는데 실패(다음에 다시)
  발송 결과         성공 · 실패 후 재시도 성공 · 3회 재시도 모두 실패 · 429(기다리라는 응답)
오늘은 2026-11-16 (tests/conftest.py DEMO_TODAY). 지금 시각은 monkeypatch 로 11-16 12:00 에 고정한다.
"""

from datetime import date, datetime

import pytest

from app import config
from app.pd.external import notifier
from app.pd.notify import send_log
from app.pd.notify.notify_ctl import NotifyCtl
from app.pd.user import channel

HOOK = "https://discord.com/api/webhooks/123456789/abcdefghijkl-XYZ_0"


@pytest.fixture
def ctl(world, monkeypatch):
    """알림 제어 + 발송 스텁. 계정 A만 채널을 둔다. sent 에 (주소, 메시지)가 쌓인다."""
    monkeypatch.setattr(config, "now", lambda: datetime(2026, 11, 16, 12, 0))
    monkeypatch.setattr(config, "today", lambda: date(2026, 11, 16))
    monkeypatch.setattr(config, "NOTIFY_RETRY_DELAY_SEC", 0)
    c = NotifyCtl()
    c.sent, c.answers = [], []

    def fake_send(ch, message):
        c.sent.append((ch["address"], message))
        if c.answers:
            return c.answers.pop(0)
        return {"ok": True, "status": 204, "error": None, "retry_after": None}

    monkeypatch.setattr(notifier, "send", fake_send)
    channel.save(world.a, "discord", HOOK)
    c.world = world
    return c


def _fail(status=500, retry_after=None):
    return {"ok": False, "status": status, "error": f"HTTP {status}", "retry_after": retry_after}


# ---- 선별 (정상 2~3, 대안 1) ----
@pytest.mark.parametrize(
    "deadline, sent",
    [
        ("2026-11-16 18:00", True),  # D-day, 아직 마감 전
        ("2026-11-19 23:59", True),  # D-3 (경계 안)
        ("2026-11-20 09:00", False),  # D-4 (경계 밖)
        ("2026-11-16 11:59", False),  # 오늘인데 이미 마감 (마감 후 발송 0건)
        (None, False),  # 마감일 모름
    ],
    ids=["UT-N-01", "UT-N-02", "UT-N-03", "UT-N-04", "UT-N-05"],
)
def test_deadline_window(ctl, deadline, sent):
    ctl.world.notice(deadline, title="대상 공고")
    r = ctl.start()["result"][0]
    assert bool(ctl.sent) is sent and (r["ok"] is True) is sent


def test_only_possible_and_unviewed(ctl):
    """UT-N-06 지원 불가·확인 필요·이미 연 공고는 빼고, 지원 가능이면서 안 연 공고만 보낸다."""
    w = ctl.world
    w.notice("2026-11-17 18:00", grade="4학년", title="지원 불가 공고")
    w.notice("2026-11-17 18:00", status="확인 필요", title="확인 필요 공고")
    seen = w.notice("2026-11-17 18:00", title="이미 연 공고")
    w.view(w.a, seen, "2026-11-16T10:00:00")
    w.notice("2026-11-17 18:00", title="보낼 공고")
    ctl.start()
    ((_, msg),) = ctl.sent
    assert (
        "보낼 공고" in msg and "지원 불가 공고" not in msg and "확인 필요 공고" not in msg and "이미 연 공고" not in msg
    )


def test_no_channel_no_profile_skip(ctl):
    """UT-N-07 채널 없는 계정(B)은 대상이 아니고, 보낼 공고가 없으면 그 계정은 건너뛴다 (대안 1)."""
    results = ctl.start()["result"]
    assert [r["account_id"] for r in results] == [ctl.world.a]
    assert results[0]["note"] == "보낼 공고 없음" and ctl.sent == []


# ---- 메시지 (정상 4, 대안 2) ----
def test_grouped_message_sorted_by_deadline(ctl):
    """UT-N-08 여러 건이면 마감 가까운 순으로 묶어 메시지 하나. D-day·제목·출처·마감 일시·상세 링크가 들어간다."""
    w = ctl.world
    late = w.notice("2026-11-19 10:00", title="늦은 공고")
    soon = w.notice("2026-11-17 18:00", title="빠른 공고")
    ctl.start()
    ((_, msg),) = ctl.sent
    assert msg.startswith("**[놓칠뻔] 마감 임박 공고 2건**")
    assert msg.index("빠른 공고") < msg.index("늦은 공고")
    assert "**D-1** 빠른 공고" in msg and "**D-3** 늦은 공고" in msg and "마감 11-17(화) 18:00" in msg
    assert f"/notices/{soon}?back=alert>" in msg and f"/notices/{late}?back=alert>" in msg


def test_message_fits_discord_limit(ctl):
    """UT-N-09 2000자를 넘으면 들어가는 데까지만 보내고, 남은 공고는 다음 주기에 보낸다."""
    for k in range(40):
        ctl.world.notice("2026-11-18 18:00", title=f"아주 긴 제목의 공고 {k} " + "가" * 40)
    ctl.start()
    ((_, msg),) = ctl.sent
    first = len(send_log.sent_ids(ctl.world.a))
    assert len(msg) <= notifier.MAX_LEN and 0 < first < 40
    ctl.start()
    assert len(send_log.sent_ids(ctl.world.a)) > first  # 다음 주기에 나머지


# ---- 기록과 재발송 (정상 7, 예외 1·2) ----
def test_sent_once(ctl):
    """UT-N-10 성공한 공고는 기록하고 다음 주기에 다시 보내지 않는다."""
    nid = ctl.world.notice("2026-11-17 18:00")
    ctl.start()
    ctl.start()
    assert len(ctl.sent) == 1 and send_log.sent_ids(ctl.world.a) == {nid}
    (row,) = send_log.recent(ctl.world.a)
    assert (row["result"], row["retry"]) == ("성공", 0)


def test_retry_then_success(ctl):
    """UT-N-11 두 번 실패한 뒤 세 번째에 성공 → 성공, 재시도 2회로 기록."""
    ctl.world.notice("2026-11-17 18:00")
    ctl.answers = [_fail(), _fail()]
    r = ctl.start()["result"][0]
    assert len(ctl.sent) == 3 and r["ok"] and r["retry"] == 2
    assert send_log.recent(ctl.world.a)[0]["retry"] == 2


def test_all_retries_fail_then_next_cycle(ctl):
    """UT-N-12 처음 + 재발송 3회 모두 실패 → 실패 기록(재시도 3), 다음 주기에 다시 시도해 성공."""
    nid = ctl.world.notice("2026-11-17 18:00")
    ctl.answers = [_fail()] * 4
    r = ctl.start()["result"][0]
    assert len(ctl.sent) == 4 and r["ok"] is False and r["retry"] == 3 and r["error"] == "HTTP 500"
    assert send_log.sent_ids(ctl.world.a) == set()
    ctl.start()
    assert len(ctl.sent) == 5 and send_log.sent_ids(ctl.world.a) == {nid}


def test_rate_limit_waits(ctl, monkeypatch):
    """UT-N-13 디스코드가 429와 retry_after 를 주면 그만큼(최대 10초) 기다렸다 다시 보낸다."""
    waits = []
    monkeypatch.setattr("app.pd.notify.notify_ctl.time.sleep", waits.append)
    ctl.world.notice("2026-11-17 18:00")
    ctl.answers = [_fail(429, retry_after=2.5)]
    assert ctl.start()["result"][0]["ok"] and waits == [2.5]


# ---- 채널 저장 (UC6 시작 조건) ----
@pytest.mark.parametrize(
    "address, ok",
    [
        (HOOK, True),
        ("https://ptb.discord.com/api/webhooks/1/abc", True),
        ("https://discordapp.com/api/webhooks/1/abc", True),
        ("http://discord.com/api/webhooks/1/abc", False),  # https 아님
        ("https://discord.com.evil.example/api/webhooks/1/abc", False),  # 다른 사이트
        ("https://discord.com/api/webhooks/abc", False),  # 번호 없음
        ("", False),
    ],
    ids=["UT-N-14", "UT-N-15", "UT-N-16", "UT-N-17", "UT-N-18", "UT-N-19", "UT-N-20"],
)
def test_save_channel_validation(world, address, ok):
    c = NotifyCtl()
    assert c.save_channel(world.b, address)[0] is ok
    assert (channel.find(world.b) is not None) is ok


def test_channel_replace_mask_remove(world):
    """UT-N-21 다시 저장하면 바꾸고(계정당 하나), 화면에는 주소 끝 4자만 보이며, 해제하면 없어진다."""
    c = NotifyCtl()
    c.save_channel(world.b, "https://discord.com/api/webhooks/1/old-token-1111")
    c.save_channel(world.b, HOOK)
    shown = c.channel_of(world.b)
    assert len(channel.with_channel()) == 1 and shown["address"] == HOOK
    assert shown["masked"].endswith("…" + HOOK[-4:]) and "abcdefgh" not in shown["masked"]
    c.remove_channel(world.b)
    assert c.channel_of(world.b) is None


# ---- 알림 링크 주소 경고 (운영 모드) ----
@pytest.mark.parametrize(
    "demo, url, warn",
    [
        (False, "http://127.0.0.1:8000", True),
        (False, "http://localhost:8000", True),
        (False, "http://0.0.0.0:8000", True),  # HOST=0.0.0.0 일 때 기본 SELF_URL
        (False, "https://notchil.example.com", False),
        (False, "http://192.168.0.10:8000", False),
        (True, "http://127.0.0.1:8000", False),  # 시연 모드는 같은 노트북에서 여니까 경고 안 함
    ],
    ids=["UT-N-22", "UT-N-23", "UT-N-24", "UT-N-25", "UT-N-26", "UT-N-27"],
)
def test_self_url_warning(monkeypatch, demo, url, warn):
    monkeypatch.setattr(config, "DEMO_MODE", demo)
    monkeypatch.setattr(config, "SELF_URL", url)
    msg = config.self_url_warning()
    assert (msg is not None) is warn
    if warn:
        assert url in msg and "SELF_URL" in msg
