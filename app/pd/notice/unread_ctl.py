"""<<control>> 미열람 집계 제어 — 지원 자격을 충족하는 공고 중 마감까지 열어 보지 않은 비율 (US-11, UC7 운영자).

비즈니스 목표: 학기 말 기준, 지원 자격을 충족하는 행사 공지 중 마감까지 미열람 비율 20% 이하
분모는 '지원 가능' 판정 공고다 (중간발표 01 비즈니스 목표 · 백로그 #14 · README 1장, 2026-11-29 확정).
'확인 필요'까지 넣은 비율은 화면에 참고 값으로 함께 보여 준다. UNREAD_INCLUDE_CHECK=1 이면 둘을 바꿔
확인 필요 포함을 목표 지표로 쓴다 (v4.0까지의 README 1장 정의, .env 한 줄로 바꿈).

센 단위는 (계정, 공지) 한 쌍이다.
  분모  프로필이 있는 계정마다, 그 계정의 관심 출처 공지 중 판정이 분모 대상이고 기준 시각 전에 마감된 공지
  분자  그중 마감 시각까지 열람 기록이 없는 쌍. 마감 뒤에 연 것도 미열람 ('마감 후 열람'으로 따로 보여 줌)
확인 필요 포함 값에서도 확인 필요 공고는 열지 않았을 때만 미열람으로 센다
(연 것까지 미열람으로 세면 확인 필요 공고가 많을수록 목표를 맞출 수 없다).
마감일을 확인하지 못한 공지는 '마감까지'를 정할 수 없어 분모에서 빼고 개수만 따로 센다.
판정 결과는 저장하지 않으므로(판정 결과 실체 삭제 결정) 지금 프로필로 다시 판정한 결과로 센다.

기준일
  오늘(기본)   지금 시각까지 마감된 공지로 센다 (확정값)
  오늘 이후    그날 끝까지 마감되는 공지를 지금까지의 열람 기록으로 센다 (학기 말 예상치, 시연에서 씀)
  오늘 이전    그날 끝까지 마감된 공지만 센다
"""

from datetime import datetime, time

from ... import config
from ..user import profile
from . import engine, notice, view_log

POSSIBLE, CHECK = "지원 가능", "확인 필요"


def _cutoff(base):
    today = config.today()
    if base == today:
        return config.now()
    return datetime.combine(base, time(23, 59, 59))


def _ratio(unread, total):  # 미열람 비율을 계산한다() : 비율
    return None if total == 0 else unread / total


def _summary(pairs):
    total = len(pairs)
    in_time = sum(p["in_time"] for p in pairs)
    late = sum(p["late"] for p in pairs)
    unread = total - in_time
    ratio = _ratio(unread, total)
    return {
        "total": total,
        "viewed": in_time,
        "unread": unread,
        "late": late,
        "ratio": ratio,
        "achieved": None if ratio is None else ratio <= config.UNREAD_GOAL,  # 목표와 비교한다(비율, 목표 비율)
    }


def aggregate(base=None):  # 미열람 비율을 집계한다(기준일)
    base = base or config.today()
    cutoff = _cutoff(base)
    notices = {}
    closed, still_open = [], []
    undated = []  # 마감일 없는 쌍의 판정
    profiles = profile.all_profiles()  # 조회한다() : 프로필 목록
    for prof in profiles:
        judged = engine.judge(prof)  # 판정한다(프로필) : 판정 목록
        seen = view_log.viewed_times(prof["account_id"])  # 열람 시각을 조회한다(계정)
        for nid, j in judged.items():
            if j["verdict"] not in (POSSIBLE, CHECK):
                continue
            n = notices.get(nid) or notices.setdefault(nid, notice.get(nid))  # 조회한다(번호) : 공지
            due = notice.deadline_at(n["deadline"])
            if due is None:
                undated.append(j["verdict"])
                continue
            at = seen.get(nid)
            viewed_at = datetime.fromisoformat(at) if at else None
            pair = {  # 분류한다(공지, 마감일, 열람 시각, 기준 시각)
                "notice_id": nid,
                "verdict": j["verdict"],
                "in_time": viewed_at is not None and viewed_at <= due,
                "late": viewed_at is not None and viewed_at > due,
                "due": due,
            }
            (closed if due < cutoff else still_open).append(pair)

    per_notice = {}
    for p in closed:
        row = per_notice.setdefault(
            p["notice_id"],
            {"notice": notices[p["notice_id"]], "verdict": p["verdict"], "targets": 0, "viewed": 0},
        )
        row["targets"] += 1
        row["viewed"] += p["in_time"]

    include_check = config.UNREAD_INCLUDE_CHECK
    verdicts = (POSSIBLE, CHECK) if include_check else (POSSIBLE,)
    possible_only = _summary([p for p in closed if p["verdict"] == POSSIBLE])
    with_check = _summary(closed)
    return {
        "base": base,
        "today": config.today(),
        "projection": base > config.today(),
        "cutoff": cutoff,
        "goal": config.UNREAD_GOAL,
        "accounts": len(profiles),
        "include_check": include_check,
        "target": with_check if include_check else possible_only,  # 목표 지표
        "reference": possible_only if include_check else with_check,  # 참고 값 (다른 정의)
        "possible": possible_only,  # 지원 가능만 (중간발표 01 · 백로그 #14 · README 1장)
        "with_check": with_check,  # 확인 필요 포함 (참고 값)
        "open": _summary([p for p in still_open if p["verdict"] in verdicts]),  # 아직 마감 전 (참고)
        "undated": sum(v in verdicts for v in undated),
        "notices": sorted(per_notice.values(), key=lambda r: (r["notice"]["deadline"] or "", r["notice"]["id"])),
    }
