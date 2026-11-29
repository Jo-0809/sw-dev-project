"""<<control>> 공고 조회 제어 — 목록·상세 조회, 마감일 순 정렬, 열람 기록 (UC5).

정상   목록 요청 → 프로필 조회 → 판정 엔진 → 지원 가능 공지를 마감일 순 정렬 → 표시
대안 1 전체 보기 (지원 불가·확인 필요·모집 공고 아님까지)
대안 2 원문 링크 선택 → 원문 페이지
대안 3 달력 보기 → 지원 가능 공고를 마감일 칸에 표시 (US-09 마감 D-day 달력, SPRINT 3에서 추가)
예외 1 프로필 없음 → 프로필 입력 화면 (2-1)
예외 2 지원 가능 공고 없음 → '현재 지원 가능한 공고가 없습니다' (5-6)
"""

import calendar
from datetime import date

from ... import config
from ..source import subscription
from ..user import profile
from . import condition, engine, notice, view_log

_ORDER = {"지원 가능": 0, "확인 필요": 1, "지원 불가": 2, "추출 중": 3}


def _dday(deadline):
    if not deadline:
        return None
    try:
        d = date.fromisoformat(deadline[:10])
    except ValueError:
        return None
    return (d - config.today()).days


def _sort_by_deadline(items):  # 지원 가능 공지를 마감일 순으로 정렬한다()
    return sorted(
        items,
        key=lambda x: (x["dday"] is None, x["dday"] if x["dday"] is not None else 0, x["notice"]["deadline"] or ""),
    )


def _not_judged(n):
    """판정하지 않은 공지의 판정 칸. 모집 공고 아님은 판정이 아니라 수집 단계 분류라 판정 값이 없다 (None)."""
    verdict = None if n["status"] == notice.NOT_RECRUIT else "추출 중"
    return {"verdict": verdict, "rows": [], "unmet": [], "reason": None}


def _collect_items(account_id, view):
    """프로필·관심 출처 공지를 판정해 목록 항목으로 만든다. 프로필이 없으면 items 없이 돌려준다 (예외 1)."""
    prof = profile.find(account_id)
    subs = subscription.find(account_id)
    out = {
        "profile": prof,
        "subscriptions": subs,
        "items": [],
        "counts": {},
        "view": view,
        "past_count": 0,
        "not_recruit": [],
    }
    if prof is None:  # 예외 1
        return out, [], []
    judged = engine.judge(prof)  # 판정한다(프로필) : 판정 목록
    viewed = view_log.viewed(account_id)
    items = []
    for n in notice.list_for([s["id"] for s in subs]):
        j = judged.get(n["id"]) or _not_judged(n)
        dd = _dday(n["deadline"])
        items.append(
            {
                "notice": n,
                "verdict": j["verdict"],
                "reason": j["reason"],
                "unmet": j["unmet"],
                "dday": dd,
                "expired": dd is not None and dd < 0,
                "viewed": n["id"] in viewed,
            }
        )
    # 모집 공고 아님(UC4 대안 3)은 판정 목록에서 빼고 전체 보기 맨 아래에 접어 둔다 (팀 결정 2026-11-21)
    out["not_recruit"] = sorted(
        [i for i in items if i["notice"]["status"] == notice.NOT_RECRUIT], key=lambda i: -i["notice"]["id"]
    )
    items = [i for i in items if i["notice"]["status"] != notice.NOT_RECRUIT]
    live = [i for i in items if not i["expired"]]
    past = [i for i in items if i["expired"]]
    out["past_count"] = len(past)
    out["counts"] = {
        "지원 가능": sum(i["verdict"] == "지원 가능" for i in live),
        "전체": len(live),
        "확인 필요": sum(i["verdict"] == "확인 필요" for i in live),
    }
    return out, live, past


def request_list(account_id):  # 공고 목록을 요청한다(계정)
    """지원 가능 공고만, 마감일 가까운 순 (정상 흐름, 5-1 메인 화면)."""
    out, live, _ = _collect_items(account_id, "possible")
    out["items"] = _sort_by_deadline([i for i in live if i["verdict"] == "지원 가능"])
    return out


def request_all(account_id, include_past=False):  # 전체 목록을 요청한다() : 판정 목록 전체
    """대안 1 전체 보기: 지원 불가·확인 필요까지. 마감일 미확인은 맨 뒤.
    모집 공고 아님은 판정이 아니라서 items 에 넣지 않고 not_recruit 로 따로 돌려준다 (화면 맨 아래에 접어 둠).
    include_past: 시연용으로 마감 지난 공고도 맨 아래에 (저장된 실제 공지 확인용)."""
    out, live, past = _collect_items(account_id, "all")
    dated = _sort_by_deadline([i for i in live if i["dday"] is not None])
    undated = sorted([i for i in live if i["dday"] is None], key=lambda i: _ORDER.get(i["verdict"], 9))
    out["items"] = dated + undated
    if include_past:
        out["items"] += sorted(past, key=lambda i: i["notice"]["deadline"] or "", reverse=True)
    return out


def request_detail(account_id, notice_id):  # 상세를 요청한다(계정, 번호)
    n = notice.get(notice_id)  # 조회한다(번호) : 공지
    if n is None or not any(s["id"] == n["source_id"] for s in subscription.find(account_id)):
        return None
    prof = profile.find(account_id)
    conds = condition.find(notice_id)  # 조회한다(번호) : 참여 조건
    j = (engine.judge(prof).get(notice_id) if prof else None) or _not_judged(n)  # 판정한다(프로필)
    view_log.save(account_id, notice_id)  # 저장한다(계정, 번호, 열람 시각)
    return {
        "notice": n,
        "judgement": j,
        "conditions": conds,
        "profile": prof,
        "dday": _dday(n["deadline"]),
        "verified": [c for c in conds if c["verified"]],
    }


def request_calendar(account_id, year=None, month=None):  # 달력을 요청한다(계정, 월)
    """대안 3: 지원 가능 공고를 마감일 칸에 놓은 한 달 달력 (월요일 시작). 마감 지난 지원 가능 공고도 흐리게 둔다.
    마감일을 확인하지 못한 공고는 칸이 없어 개수만 돌려준다."""
    today = config.today()
    year, month = year or today.year, month or today.month
    out, live, past = _collect_items(account_id, "calendar")
    possible = [i for i in live + past if i["verdict"] == "지원 가능"]
    by_day = {}  # 지원 가능 공지를 마감일 칸에 놓는다(판정 목록, 월)
    for i in _sort_by_deadline([i for i in possible if i["dday"] is not None]):
        d = date.fromisoformat(i["notice"]["deadline"][:10])
        by_day.setdefault(d, []).append(i)
    weeks = [
        [{"date": d, "in_month": d.month == month, "today": d == today, "items": by_day.get(d, [])} for d in week]
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    ]
    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
    out.update(
        year=year,
        month=month,
        weeks=weeks,
        prev=f"{prev_y}-{prev_m:02d}",
        next=f"{next_y}-{next_m:02d}",
        this_month=sum(len(v) for d, v in by_day.items() if (d.year, d.month) == (year, month)),
        undated=sum(i["dday"] is None for i in possible),
    )
    return out
