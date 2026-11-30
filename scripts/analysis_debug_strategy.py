"""밝힌 전략이 왜 비는지 확인용 (Data · 김지유). LLM 1번 부른다. 저장하지 않는다.

실행:  python scripts/analysis_debug_strategy.py demo2
"""
import importlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LLM_MOCK"] = "0"

from dotenv import load_dotenv  # noqa: E402

from src.config import DEMO_DIR, ROOT  # noqa: E402

load_dotenv(ROOT / ".env", override=False)
ST = importlib.import_module("src.analysis.strategy")


def main(mid: str) -> None:
    data = json.loads((DEMO_DIR / mid / "manager_data.json").read_text(encoding="utf-8"))
    data = data.get("result", data)
    adv = data.get("adv2a_new") or {}
    items = adv.get("items") or {}
    print("고친 파일인가:", hasattr(ST, "candidates_for"))
    print("ADV 2A Item 길이:", {k: len(v) for k, v in items.items()})

    hits = ST._search(mid)
    print(f"\n근거 검색 결과 {len(hits)}개")
    for h in hits:
        print("  -", h.get("source"), "|", (h.get("quote") or "")[:120])
    cand = ST.candidates_for(data)                 # 실제 코드와 같은 함수로 후보를 만든다
    print(f"\nLLM 에 보낼 후보 {len(cand)}자. 앞부분:\n  {cand[:400]}")

    resp = ST.call_llm("analyst", (ST.PROMPT_DIR / "strategy_system.md").read_text(encoding="utf-8"),
                       (ST.PROMPT_DIR / "strategy_user.md").read_text(encoding="utf-8").format(
                           manager_name=data.get("manager_name", ""), candidates=cand),
                       json_keys=["quotes", "summary"])
    print("\nLLM 응답 summary:", repr(resp.get("summary")))
    bodies = {k: ST._norm(v) for k, v in items.items()}
    for q in resp.get("quotes") or []:
        nq = ST._norm(q)
        where = [k for k, b in bodies.items() if nq in b]
        print(f"\n  인용({len(nq)}자) → {'원문에 있음 Item ' + ','.join(where) if where else '원문에 없음'}")
        print("   ", nq[:300])
        if not where and len(nq) > 30:
            head = nq[:30]
            print("    앞 30자가 원문에 있나:", any(head in b for b in bodies.values()))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo2")
