"""<<boundary>> 알림 발송 연결 — 알림 채널로 메시지를 보낸다 (UC6 정상 5~6).

채널은 디스코드 웹훅 하나다 (팀 결정 2026-11-29). 이메일은 추가할 수 있게 채널 종류(kind)로 나눠 두었다.
웹훅 주소는 그 채널에 글을 쓸 수 있는 비밀값이라, 오류 메시지나 기록에 주소를 남기지 않는다.
시연 모드에서는 이 서버의 모의 디스코드(/mock/discord/이름)도 받는다 (인터넷 없이 시연).
"""

import re

import requests

from ... import config

DISCORD = "discord"
MAX_LEN = 2000  # 디스코드 메시지 글자 수 제한
_DISCORD_URL = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+$")


class NotifierError(Exception):
    """발송 실패."""


def valid_address(address):  # 설계 외: 채널 주소 형식을 확인한다(주소) : 맞는지
    address = (address or "").strip()
    if _DISCORD_URL.match(address):
        return True
    return config.DEMO_MODE and address.startswith(config.SELF_URL.rstrip("/") + "/mock/discord/")


def mask(address):  # 설계 외: 화면에 보일 때 비밀 부분을 가린다
    if not address:
        return ""
    head, _, token = address.rpartition("/")
    return f"{head}/…{token[-4:]}" if len(token) > 8 else address


def send(channel, message):  # 발송한다(채널, 메시지) : 결과
    """결과 {"ok", "status"(HTTP 코드, 접속 실패면 None), "error", "retry_after"(초, 429일 때)}."""
    if channel.get("kind") != DISCORD:
        return {
            "ok": False,
            "status": None,
            "error": f"지원하지 않는 채널 ({channel.get('kind')})",
            "retry_after": None,
        }
    body = {"content": message[:MAX_LEN], "username": "놓칠뻔", "allowed_mentions": {"parse": []}}
    try:
        r = requests.post(
            channel["address"], json=body, timeout=config.HTTP_TIMEOUT, headers={"User-Agent": config.USER_AGENT}
        )
    except requests.RequestException as e:
        return {"ok": False, "status": None, "error": f"접속 실패 ({type(e).__name__})", "retry_after": None}
    if r.status_code in (200, 204):
        return {"ok": True, "status": r.status_code, "error": None, "retry_after": None}
    retry_after = None
    if r.status_code == 429:  # 디스코드 요청 한도
        try:
            retry_after = float(r.json().get("retry_after"))
        except (ValueError, TypeError, AttributeError):
            retry_after = None
    return {"ok": False, "status": r.status_code, "error": f"HTTP {r.status_code}", "retry_after": retry_after}
