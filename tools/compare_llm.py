"""추출 API 비교 — 저장된 실제 공지 50건으로 규칙 기반·Gemini·Anthropic 을 같은 정답 라벨로 채점한다.

    python tools/compare_llm.py                     # 쓸 수 있는 방법 모두 (녹화가 있으면 재생, 없으면 API 호출 후 녹화)
    python tools/compare_llm.py --mode live         # 녹화를 무시하고 다시 호출 (요금 발생)
    python tools/compare_llm.py --mode replay       # 녹화만으로 채점 (API 호출 없음)
    python tools/compare_llm.py --only gemini,rule  # 일부만
    python tools/compare_llm.py --part 2/3          # 녹화만: 표본을 셋으로 나눈 둘째 몫만 Gemini 호출 (채점 안 함)

--part 는 무료 등급 한도(모델당 하루 20번) 때문에 팀원이 각자 키로 나눠 녹화할 때 쓴다.
녹화가 이미 있는 공지는 부르지 않고, 429(한도 초과)가 나오면 바로 멈춘다. 결과 파일은 만들지 않는다.

키는 .env 의 GEMINI_API_KEY / ANTHROPIC_API_KEY 에서 읽는다. 결과는 evaluation/results/ 에 저장된다.
표본이 50건(채점 48건)으로 품질 시나리오 #1 기준(100건)의 절반이라 '중간 측정값'이다.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔에서 한글 깨짐 방지

from app.demo import evaluation  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="auto", choices=["auto", "live", "replay"])
ap.add_argument("--only", default="")
ap.add_argument("--part", default="", help="녹화만 (예: 1/3)")
a = ap.parse_args()


def record_part(part):
    """표본 중 이 몫(k/n)의 공지만 Gemini 로 녹화한다. 실패하면 2번까지 다시 (503 일시 과부하는 20초 쉬고), 429면 멈춤."""
    import time

    from app.pd.external import llm_client

    k, n = (int(x) for x in part.split("/"))
    todo = [e["parsed"] for e in evaluation.eval_notices() if not e["label"].get("exclude") and e["parsed"]]
    mine = [p for i, p in enumerate(todo) if i % n == k - 1]
    new = [p for p in mine if llm_client.recorded("gemini", p["title"], p["body"]) is None]
    print(f"몫 {part}: {len(mine)}건 중 녹화 없음 {len(new)}건 (모델 {llm_client.model_of('gemini')})")
    done = 0
    for i, p in enumerate(new, 1):
        for attempt in range(3):
            try:
                _, info = llm_client.extract_conditions(p["title"], p["body"], provider="gemini", mode="auto")
                done += 1
                print(f"  {i}/{len(new)} 녹화 {info['latency_ms']}ms  {p['title'][:40]}")
                break
            except llm_client.LLMUnavailableError as e:
                sys.exit(f"실행 못 함: {e} (.env 의 GEMINI_API_KEY 확인)")
            except llm_client.LLMError as e:
                msg = str(e)
                if msg.startswith("HTTP 429"):
                    print(f"\n한도 초과(429)로 멈춤. 녹화 {done}건. 내일 같은 명령을 다시 돌리면 남은 것만 부른다.")
                    return
                wait = 20 if msg.startswith("HTTP 503") else 0
                print(f"  {i}/{len(new)} 실패 ({msg[:60]}) → {f'{wait}초 뒤 다시' if attempt < 2 else '건너뜀'}")
                if attempt < 2 and wait:
                    time.sleep(wait)
    print(f"\n끝. 새로 녹화 {done}건 → recordings/llm/gemini/ 의 새 파일을 보내 주면 된다.")


if a.part:
    record_part(a.part)
    sys.exit(0)

usable = {m["id"]: m for m in evaluation.availability()}
for m in usable.values():
    print(f"  {m['name']:<22} {m['note']}")
methods = [x.strip() for x in a.only.split(",") if x.strip()] or [k for k, m in usable.items() if m["usable"]]
if a.mode == "live":
    methods = [m for m in methods if m == "rule" or usable[m]["has_key"]]
print(f"\n실행: {', '.join(methods)}  (mode={a.mode})\n")
res = evaluation.run_compare(methods, mode=a.mode, progress=lambda t: print("  ", t, end="\r"))
print(" " * 60)
print(evaluation.summary_table(res))
s = res["results"][0]["summary"]
print(f"\n표본 {s['sample_total']}건 중 채점 {s['scored']}건 (이미지 본문 {s['excluded']}건 제외) · 중간 측정값")
print(f"정답 라벨: {res['labels_status']}")
print("결과 파일: evaluation/results/latest.json")
