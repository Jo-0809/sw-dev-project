"""<<boundary>> 공고 상세 화면 (UC5, 5-3 ~ 5-5). 목록·달력·알림 링크(back=alert)에서 들어온다."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..pd.notice import query_ctl
from . import common

router = APIRouter()


@router.get("/notices/{notice_id}", response_class=HTMLResponse)
def notice_detail(request: Request, notice_id: int, back: str = "possible"):
    aid = common.current_account(request)
    if not aid:  # 알림 링크로 들어왔는데 세션이 없으면 로그인한 뒤 이 화면으로 (UI 6-1)
        return common.login_redirect(str(request.url.path) + (f"?{request.url.query}" if request.url.query else ""))
    d = query_ctl.request_detail(aid, notice_id)  # 상세를 요청한다(계정, 번호)
    if d is None:
        return common.redirect("/notices")
    return common.render(request, "detail_view.html", aid, d=d, back=back)
