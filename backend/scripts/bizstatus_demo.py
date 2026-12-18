"""사업자 상태 조회 시연 — 가상 업체 3곳을 조회하고 판정을 보여 준다.

    cd backend
    uv run python scripts/bizstatus_demo.py           # 폐업·정상·실패 3건 (LangSmith 기록 3건)
    uv run python scripts/bizstatus_demo.py --one     # 폐업 1건만 (LangSmith 기록 1건)

.env에 LANGSMITH_TRACING=true, LANGSMITH_API_KEY가 있으면 LangSmith 프로젝트에 기록이 남는다.
없으면 화면에만 출력한다. 모델 호출은 없다 (비용 0원).
NTS_SERVICE_KEY가 없으면 가짜 명부를 쓴다. 번호는 모두 가상이다.
"""

import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

from app.bizstatus import run_status_check  # noqa: E402
from app.config import ROOT_DIR  # noqa: E402

CASES = [
    ("B필라테스 합정점 (공지 없이 폐업)", "000-00-00002"),
    ("A필라테스 연남점 (정상 영업)", "000-00-00001"),
    ("조회 서버가 응답 없음", "000-00-00009"),
]
LABEL = {"ACTION": "먼저 알림", "SILENT": "침묵", "HOLD": "보류", None: "공지 판단 그대로"}


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")  # LangSmith는 환경변수로 켜진다
    cases = CASES[:1] if "--one" in sys.argv else CASES
    for name, no in cases:
        v = run_status_check(no, as_of=date(2026, 12, 18))["verdict"]
        print(f"{name:28} → {LABEL[v['decision']]:6} | {v['message']}")
    if os.getenv("LANGSMITH_API_KEY") and os.getenv("LANGSMITH_TRACING", "").lower() == "true":
        from langsmith.run_trees import get_cached_client

        get_cached_client().flush()  # 끝나기 전에 기록을 다 보낸다
        project = os.getenv("LANGSMITH_PROJECT", "default")
        print(f"\nLangSmith 프로젝트 '{project}'에 기록 {len(cases)}건을 보냈어요.")
    else:
        print("\nLangSmith 열쇠가 없어 기록은 남기지 않았어요 (.env의 LANGSMITH_API_KEY).")


if __name__ == "__main__":
    main()
