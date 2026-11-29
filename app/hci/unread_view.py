"""<<boundary>> 미열람 비율 화면 (UC7 운영자, US-11) — 비즈니스 목표(미열람 비율 20% 이하) 달성 여부를 보여 준다.

운영자(설정 ADMIN_IDS, 시연 모드의 시연 계정)만 연다. 계정별 값은 보여 주지 않고 합계와 공지별 수만 보여 준다.
"""

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..pd.notice import unread_ctl
from . import common

router = APIRouter()


@router.get("/stats", response_class=HTMLResponse)
def unread_page(request: Request, base: str = ""):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect("/stats")
    if not common.is_admin(aid):
        return HTMLResponse("운영자만 볼 수 있는 화면입니다.", status_code=403)
    try:
        base_date = date.fromisoformat(base) if base else None
    except ValueError:
        base_date = None
    data = unread_ctl.aggregate(base_date)  # 미열람 비율을 집계한다(기준일)
    return common.render(request, "unread_view.html", aid, data=data)
