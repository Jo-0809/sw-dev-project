"""<<boundary>> 마감 달력 화면 (UC5 대안 3, US-09 마감 D-day 달력) — 지원 가능 공고를 마감일 칸에 보여 준다."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..pd.notice import query_ctl
from . import common

router = APIRouter()


def _month(text):
    try:
        y, m = (int(x) for x in text.split("-"))
        return (y, m) if 1 <= m <= 12 and 2000 <= y <= 2100 else (None, None)
    except ValueError:
        return None, None


@router.get("/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, month: str = ""):
    aid = common.current_account(request)
    if not aid:
        return common.login_redirect("/calendar")
    y, m = _month(month) if month else (None, None)
    data = query_ctl.request_calendar(aid, y, m)  # 달력을 요청한다(계정, 월)
    if data["profile"] is None:  # UC5 예외 1 → 2-1
        return common.redirect("/profile?first=1")
    return common.render(request, "calendar_view.html", aid, data=data)
