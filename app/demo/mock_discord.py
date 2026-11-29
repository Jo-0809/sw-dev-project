"""모의 디스코드 (시연·테스트용) — 디스코드 웹훅과 같은 방식으로 메시지를 받아 화면에 보여 준다.

인터넷이 없거나 디스코드 서버를 만들지 않았어도 UC6 알림을 시연할 수 있게 한다.
  POST /mock/discord/{이름}   웹훅 받기 (디스코드처럼 204). 이름이 fail 이면 500 (예외 1 재발송 시연)
  GET  /mock/discord          받은 메시지 (3초마다 새로고침)
받은 메시지는 서버 메모리에만 둔다 (서버를 다시 켜거나 시연 초기화하면 사라짐).
"""

import re
import threading
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .. import config

router = APIRouter()
_lock = threading.Lock()
messages = []  # [{"channel", "at", "username", "content"}]
FAIL_NAME = "fail"


def reset():
    with _lock:
        messages.clear()


@router.post("/mock/discord/{name}")
async def receive(name: str, request: Request):
    if name == FAIL_NAME:
        return JSONResponse({"message": "모의 실패 (시연용)"}, status_code=500)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"message": "Cannot send an empty message"}, status_code=400)
    content = (body or {}).get("content") or ""
    if not content:
        return JSONResponse({"message": "Cannot send an empty message"}, status_code=400)
    with _lock:
        messages.append(
            {
                "channel": name,
                "at": config.now().strftime("%m-%d %H:%M:%S"),
                "username": body.get("username") or "웹훅",
                "content": content,
            }
        )
    return Response(status_code=204)


def _render(content):
    """디스코드 표기 일부(**굵게**, <주소>)를 HTML로."""
    t = escape(content)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"&lt;(https?://[^\s&]+(?:&amp;[^\s&]+)*)&gt;", r'<a href="\1" target="_blank">\1</a>', t)
    return t.replace("\n", "<br>")


PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>모의 디스코드</title>
<meta http-equiv="refresh" content="3">
<style>body{{margin:0;font-family:"Noto Sans KR",sans-serif;background:#313338;color:#dbdee1}}
.top{{background:#2b2d31;padding:12px 20px;font-weight:700;color:#f2f3f5;border-bottom:1px solid #1f2023}}
.note{{background:#f0b232;color:#111;padding:6px 20px;font-size:13px}}
.wrap{{max-width:860px;margin:0 auto;padding:16px 20px}}
.msg{{display:flex;gap:14px;padding:10px 0;border-bottom:1px solid #3a3c42}}
.av{{width:40px;height:40px;border-radius:50%;background:#5865f2;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;flex:none}}
.name{{font-weight:700;color:#f2f3f5}} .bot{{background:#5865f2;color:#fff;font-size:10px;padding:1px 4px;border-radius:3px;margin-left:4px}}
.time{{color:#949ba4;font-size:12px;margin-left:6px}} .body{{margin-top:4px;line-height:1.5}} a{{color:#00a8fc}}
.empty{{color:#949ba4;padding:40px 0;text-align:center}}</style></head><body>
<div class="note">시연용 모의 디스코드입니다. 알림 설정에 <b>{base}/mock/discord/이름</b>을 넣으면 여기로 와요
 (이름을 fail 로 하면 발송 실패를 흉내 냄).</div>
<div class="top"># 놓칠뻔-알림</div><div class="wrap">{items}</div></body></html>"""


@router.get("/mock/discord", response_class=HTMLResponse)
def page():
    with _lock:
        items = list(reversed(messages))
    rows = "".join(
        f'<div class="msg"><div class="av">놓</div><div><span class="name">{escape(m["username"])}</span>'
        f'<span class="bot">앱</span><span class="time">{m["at"]} · #{escape(m["channel"])}</span>'
        f'<div class="body">{_render(m["content"])}</div></div></div>'
        for m in items
    )
    return PAGE.format(
        base=escape(config.SELF_URL.rstrip("/")), items=rows or '<p class="empty">아직 받은 메시지가 없어요.</p>'
    )
