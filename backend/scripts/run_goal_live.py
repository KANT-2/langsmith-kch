"""맡긴 일 LIVE 실행 (실제 OpenAI + LangSmith 추적). PM 승인 후에만.

    cd backend
    OPENAI_API_KEY=... LANGSMITH_API_KEY=... LANGSMITH_TRACING=true LANGSMITH_PROJECT=teddon-v15 \
      uv run python scripts/run_goal_live.py --i-approve-paid-calls > /tmp/goal_live.json

- 키가 없거나 승인 플래그가 없으면 아무 호출도 하지 않고 종료 코드 2
- 가상 사용자 A + 운영 종료 공지(공식, 로컬 비운영)로 사건을 만들고 목표를 맡겨
  Deep Agents 하위 위임 1회(계획 버전당)를 실제 모델로 실행한다. 승인·발송은 하지 않는다
- 출력: 목표 단계 상태, 위임 수, 모델 호출 수, LangSmith 프로젝트명 (Run ID는 LangSmith 화면에서
  run_name=main_agent, tag=deep_agents 로 찾는다)
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--i-approve-paid-calls", action="store_true")
    args = ap.parse_args()
    missing = [k for k in ("OPENAI_API_KEY", "LANGSMITH_API_KEY") if not os.environ.get(k)]
    if missing or not args.i_approve_paid_calls:
        print(json.dumps({"ran": False, "refusals": missing or ["paid_call_approval_missing"]}))
        return 2
    from fastapi.testclient import TestClient

    from app.api.deps import get_store
    from app.approval.store import InMemoryStore
    from app.main import app
    from tests.test_flow import CLOSURE, user

    store = InMemoryStore()
    store.save_pass(user("pass-a"))
    app.dependency_overrides[get_store] = lambda: store
    app.state.step_delay = 0
    with TestClient(app) as c:
        acc = c.post(
            "/api/notices", json={"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official"}
        ).json()
        case = c.get(acc["case_url"]).json()
        goal = c.post("/api/goals", json={"case_id": case["case_id"]}).json()
    review = next(s for s in goal["steps"] if s["kind"] == "agent_review")
    print(
        json.dumps(
            {
                "ran": True,
                "langsmith_project": os.environ.get("LANGSMITH_PROJECT"),
                "goal_status": goal["status"],
                "steps": {s["kind"]: s["status"] for s in goal["steps"]},
                "agent_review": review["result"],
                "planner": goal["planner"],
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
