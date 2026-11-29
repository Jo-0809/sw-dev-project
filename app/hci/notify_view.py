"""<<boundary>> 알림 설정 화면 (UC6 시작 조건 '알림 수신 채널이 설정되어 있다', 화면 6-2).

디스코드 웹훅 주소를 저장·해제하고, 테스트 메시지를 보내고, 이 계정의 최근 발송 기록을 본다.
알림 자체(6-1)는 디스코드 채널에 도착하는 메시지다.
"""

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from ..pd.notify.notify_ctl import alerter
from . import common

router = APIRouter()


@router.get("/notify", response_class=HTMLResponse)
def notify_page(request: Request, msg: str = ""):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect("/notify")
    return common.render(
        request,
        "notify_view.html",
        aid,
        ch=alerter.channel_of(aid),
        history=alerter.history(aid),
        msg=msg,
    )


@router.post("/notify/channel", response_class=HTMLResponse)
def save_channel(request: Request, address: str = Form("")):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect()
    ok, err = alerter.save_channel(aid, address)  # 채널을 저장한다(계정, 주소)
    if not ok:
        return common.render(
            request,
            "notify_view.html",
            aid,
            ch=alerter.channel_of(aid),
            history=alerter.history(aid),
            error=err,
            address_value=address,
        )
    return common.redirect("/notify?msg=saved")


@router.post("/notify/test")
def send_test(request: Request):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect()
    r = alerter.send_test(aid)  # 테스트 메시지를 보낸다(계정)
    return common.redirect("/notify?msg=" + ("test_ok" if r["ok"] else "test_fail"))


@router.post("/notify/remove")
def remove_channel(request: Request):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect()
    alerter.remove_channel(aid)  # 채널을 해제한다(계정)
    return common.redirect("/notify?msg=removed")
