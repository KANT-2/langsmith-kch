"""맡긴 일 LIVE 실행 (실제 모델 + LangSmith). PM 승인·비용 상한 확인 후에만.

    cd backend
    export OPENAI_API_KEY=... LANGSMITH_API_KEY=...
    export LANGSMITH_TRACING=true LANGSMITH_PROJECT=teddon-v15
    uv run python scripts/run_goal_live.py --model gpt-6-luna --max-model-calls 20 \\
        --i-approve-paid-calls --out ../eval/results/goal-live.json

종료 코드: 0 = 하위 에이전트 3역할 실제 실행 + 필수 읽기 + Run ID 확인
1 = 실행했지만 미검증·실패 / 2 = 키·승인 없음(호출 0)
- 서비스 하루 한도를 이 실행 동안 --max-model-calls로 낮춰 상한을 강제(넘으면 호출 전에 막힘)
- 가상 사용자 A + 공식 운영 종료 공지(로컬 비운영)로 사건 → 목표. 승인·발송 없음
- LangSmith Run ID는 goal_id 태그로 다시 조회해 기록(전파 지연 대비 최대 30초 재조회)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _sha() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        return None


def _runs(goal_id: str, project: str | None, wait_s: int = 30) -> list[dict]:
    try:
        from langsmith import Client
    except Exception:
        return []
    from scripts.langsmith_lookup import AUTH, RETRYABLE, flush_traces, run_succeeded

    flush_traces()
    client, deadline = Client(), time.monotonic() + wait_s
    while True:
        try:
            rows = list(
                client.list_runs(
                    project_name=project,
                    filter=f'has(tags, "goal:{goal_id}")',
                    is_root=True,
                    limit=20,
                )
            )
        except Exception as e:  # noqa: BLE001
            name = type(e).__name__
            if name in AUTH or name not in RETRYABLE or time.monotonic() > deadline:
                kind = "auth_error" if name in AUTH else "error"
                return [{"error": name, "kind": kind}]
            time.sleep(3)
            continue
        if rows or time.monotonic() > deadline:
            return [
                {
                    "run_id": str(r.id),
                    "name": r.name,
                    "status": r.status,
                    "succeeded": run_succeeded(r),
                    "start_time": str(r.start_time),
                }
                for r in rows
            ]
        time.sleep(3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-6-luna"))
    ap.add_argument("--max-model-calls", type=int, default=20)
    ap.add_argument("--i-approve-paid-calls", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    missing = [k for k in ("OPENAI_API_KEY", "LANGSMITH_API_KEY") if not os.environ.get(k)]
    if missing or not args.i_approve_paid_calls:
        print(json.dumps({"ran": False, "refusals": missing or ["paid_call_approval_missing"]}))
        return 2
    os.environ["OPENAI_MODEL"] = args.model
    os.environ["SERVICE_DAILY_LLM_CALLS"] = str(args.max_model_calls)
    from fastapi.testclient import TestClient

    from app.api.deps import get_store
    from app.approval.store import InMemoryStore
    from app.config import get_settings
    from app.main import app
    from app.usage.service_budget import SERVICE_BUDGET
    from tests.test_flow import CLOSURE, user

    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    settings = get_settings()
    store = InMemoryStore()
    store.save_pass(user("pass-a"))
    app.dependency_overrides[get_store] = lambda: store
    app.state.step_delay = 0
    started = datetime.now(UTC).isoformat()
    with TestClient(app) as c:
        acc = c.post(
            "/api/notices", json={"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official"}
        ).json()
        case = c.get(acc["case_url"]).json()
        goal = c.post("/api/goals", json={"case_id": case["case_id"]}).json()
    review = next(s for s in goal["steps"] if s["kind"] == "agent_review")
    res = review.get("result", {})
    runs = _runs(goal["goal_id"], os.environ.get("LANGSMITH_PROJECT"))
    verified = (
        review["status"] == "done"
        and res.get("delegations", 0) >= 3
        and {"get_contract", "read_source"} <= set(res.get("verified_reads", []))
        and any("run_id" in r and r.get("succeeded") for r in runs)
    )
    out = {
        "ran": True,
        "verified": verified,
        "git_sha": _sha(),
        "started_at": started,
        "model": settings.openai_model,
        "environment": {
            "python": sys.version.split()[0],
            "langsmith_project": os.environ.get("LANGSMITH_PROJECT"),
        },
        "case": {
            "case_id": case["case_id"],
            "decision": case["decision"],
            "reasons": case["reasons"],
        },
        "goal_id": goal["goal_id"],
        "goal_status": goal["status"],
        "steps": {
            s["kind"]: {
                "status": s["status"],
                "tools": [e.get("tool") for e in s.get("evidence", [])],
            }
            for s in goal["steps"]
        },
        "agent_review": res,
        "planner": goal["planner"],
        "service_usage": SERVICE_BUDGET.snapshot(settings=settings),
        "langsmith_runs": runs,
    }
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text)
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
