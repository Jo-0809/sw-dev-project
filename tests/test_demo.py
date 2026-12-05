"""시연·측정 코드(app/demo) — 규칙 기반 대체 추출, 채점, 시연 모드 경계."""

import requests
from conftest import BASE, login


def test_rule_based_fallback():
    from app.demo import mockdata
    from app.demo.rule_based import rule_based

    p = next(x for x in mockdata.POSTS if x["ntt"] == "8800105")
    r = rule_based(p["title"], mockdata.render(p["body"]))
    items = {c["item"]: c["value"] for c in r["conditions"]}
    assert r["is_recruitment"] and r["deadline"].startswith("2026-11-25")
    assert items["학년"].replace(" ", "") == "2학년이상" and items["학과"] == "전공 무관"
    q = next(x for x in mockdata.POSTS if x["ntt"] == "8800107")
    assert rule_based(q["title"], mockdata.render(q["body"]))["is_recruitment"] is False


def test_evaluation_rule_baseline():
    from app.demo import evaluation

    s = evaluation.run_method("rule")["summary"]
    assert s["sample_total"] == 50 and s["excluded"] == 2 and s["scored"] == 48
    assert s["verdict_acc"] is not None and s["fabricated"] >= 0


def test_evidence_pass_excludes_not_recruitment(monkeypatch):
    """모집 공고 아님으로 판별한 공지의 조건은 근거 통과·지어냄에서도 뺀다 (분모 pred_conds 와 같은 범위).
    2026-11-29 Gemini 측정에서 성적포기 공지의 조건 2개가 분자에만 들어가 근거 통과율이 110%로 나왔다."""
    from app.demo import evaluation
    from app.pd.collect import extract_ctl

    def fake_llm(title, body, provider=None, mode=None):
        line = next(x for x in body.splitlines() if len(x.strip()) >= 4).strip()
        fake = {"item": "기타", "value": "조건", "evidence": line}  # 원문에 있는 문장 → 근거 대조 통과
        info = {"provider": "gemini", "model": "fake", "how": "live", "recorded_at": None, "latency_ms": 1}
        if "성적포기" in title:  # 모집 공고 아님으로 판별하면서 조건도 돌려준 경우
            return {"is_recruitment": False, "conditions": [fake, fake]}, info, None
        return {"is_recruitment": True, "deadline": None, "conditions": [fake]}, info, None

    monkeypatch.setattr(extract_ctl, "run_llm", fake_llm)
    r = evaluation.run_method("gemini")
    s, rows = r["summary"], {x["ntt_sn"]: x for x in r["rows"]}
    assert rows["8707902"]["pred_conds"] == 0
    assert rows["8707902"]["verified"] == 0 and rows["8707902"]["fabricated"] == 0
    assert s["evidence_pass"] is not None and s["evidence_pass"] <= 100


def test_check_ratio_metric():
    from app.demo import evaluation

    s = evaluation.run_method("rule")["summary"]
    assert s["check_ratio"] is not None and 0 <= s["check_ratio"] <= 100
    assert evaluation.TARGETS["check_ratio"] == "10% 이하"


def test_demo_reset_only_in_demo_mode(server, monkeypatch):
    from app import config

    s = requests.Session()
    login(s)
    monkeypatch.setattr(config, "DEMO_MODE", False)
    assert s.post(BASE + "/demo/reset", allow_redirects=False).status_code == 404
    assert requests.get(BASE + "/compare", allow_redirects=False).status_code == 404


def test_demo_panels_are_injected(server):
    """시연 패널(지금 수집·시연 초기화)은 app/demo 가 관심 출처 화면에 끼운다. 화면 템플릿에는 없다."""
    from pathlib import Path

    s = requests.Session()
    login(s)
    page = s.get(BASE + "/sources").text
    assert "지금 수집" in page and "시연 초기화" in page and "추출 API 비교" in page
    tpl = (Path(__file__).resolve().parent.parent / "app" / "hci" / "templates" / "source_view.html").read_text("utf-8")
    assert "/collect" not in tpl and "/demo/reset" not in tpl


def test_example_provider_injected_only_in_demo(server):
    """예시 결과는 app/main.py 가 시연 모드에서 조건 추출 제어에 넣는다 (조건 추출 제어는 app.demo 를 모름)."""
    from app.demo import examples
    from app.pd.collect import extract_ctl

    assert extract_ctl._example_provider is examples.fallback


def test_mismatch_kinds():
    """채점 불일치 세 가지 (팀 결정 2026-11-21): 위험(숨김) / 주의(잘못 가능) / 안전(확인 필요로 돌림)."""
    from app.demo.evaluation import CAUTION, RISKY, SAFE, mismatch_kind

    assert mismatch_kind("지원 가능", "지원 가능") is None
    assert mismatch_kind("지원 불가", "지원 가능") == RISKY
    assert mismatch_kind("모집 공고 아님", "확인 필요") == RISKY
    assert mismatch_kind("지원 가능", "지원 불가") == CAUTION
    assert mismatch_kind("확인 필요", "지원 불가") == SAFE  # 아산재단


def test_labels_follow_team_decisions():
    """정답 라벨: 성적포기는 모집 공고 아님, 조우동은 조건 하나당 한 줄, 아산재단은 지원 불가, 검토 완료."""
    from app.demo import evaluation

    lab = evaluation.load_labels()
    by = {n["ntt_sn"]: n for n in lab["notices"]}
    assert lab["reviewed"] is True
    assert by["8707902"]["is_recruitment"] is False and by["8707902"]["expected_verdict"] == "모집 공고 아님"
    assert len(by["8748643"]["conditions"]) == 4
    assert by["8800783"]["expected_verdict"] == "지원 불가"
    s = evaluation.run_method("rule")["summary"]
    assert s["mismatch_risky"] + s["mismatch_caution"] + s["mismatch_safe"] == s["scored"] - round(
        s["verdict_acc"] * s["scored"] / 100
    )


def test_rule_based_academic_not_recruitment():
    from app.demo.rule_based import rule_based

    assert (
        rule_based("2026학년도 2학기 성적포기 신청안내", "신청기간: ~10.13. 신청 바랍니다")["is_recruitment"] is False
    )


def test_rule_based_academic_words_do_not_hide_recruitment():
    """학사 낱말(휴학·복학·수강신청)이 있어도 제목에 모집·선발·참가·장학·공모가 있으면 모집 공고로 본다 (숨기면 위험 오류)."""
    from app.demo.rule_based import rule_based

    body = "신청 기간: 2026. 11. 1. ~ 11. 20. 신청 바랍니다"
    for title in (
        "복학생 멘토링 프로그램 참가자 모집",
        "휴학생 대상 해외 봉사단 모집",
        "수강신청 도우미(근로장학생) 모집",
    ):
        assert rule_based(title, body)["is_recruitment"] is True, title
    assert rule_based("2026학년도 2학기 수강신청확인원 제출 안내", body)["is_recruitment"] is False
