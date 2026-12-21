"""LIVE 실행 뒤 LangSmith에 실제로 남은 최상위 Run ID를 모아 docs/traces/에 기록한다.

실행 (backend/에서, LIVE 장면을 돌린 직후):
    uv run python -m scripts.list_langsmith_runs --since 2026-12-21T12:00:00+09:00 \
        --out ../docs/traces

- LANGSMITH_API_KEY와 LANGSMITH_PROJECT가 있어야 한다. 없으면 아무것도 쓰지 않고 끝낸다
- LangSmith API가 돌려준 Run만 적는다. 지어내거나 추정한 ID는 없다
- 키·입력 원문은 기록하지 않는다 (이름·시각·상태·태그·Run ID만)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def _sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="aware ISO 시각. 이 뒤에 시작한 Run만")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--project", default=os.environ.get("LANGSMITH_PROJECT", ""))
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()
    if not os.environ.get("LANGSMITH_API_KEY") or not args.project:
        print("LANGSMITH_API_KEY와 LANGSMITH_PROJECT가 없어 기록하지 않았어요.", file=sys.stderr)
        return 2
    since = datetime.fromisoformat(args.since)
    if since.tzinfo is None:
        print("--since에는 시간대가 있어야 해요 (예: +09:00).", file=sys.stderr)
        return 2

    from langsmith import Client

    client = Client()
    rows = []
    for run in client.list_runs(
        project_name=args.project, is_root=True, start_time=since, limit=args.limit
    ):
        rows.append(
            {
                "run_id": str(run.id),
                "name": run.name,
                "start_time": run.start_time.isoformat() if run.start_time else None,
                "status": run.status,
                "error": bool(run.error),
                "tags": list(run.tags or []),
                "metadata": {
                    k: v
                    for k, v in ((run.extra or {}).get("metadata") or {}).items()
                    if k in ("case_id", "pass_id", "notice_id", "deep_agents", "personal_model")
                },
            }
        )
    rows.sort(key=lambda r: r["start_time"] or "")
    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"langsmith-runs-{_sha()}"
    (args.out / f"{stem}.json").write_text(
        json.dumps(
            {"project": args.project, "since": args.since, "runs": rows},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    lines = [
        f"# LangSmith 실행 기록 — `{_sha()}`",
        "",
        f"- 프로젝트: `{args.project}` · 기준 시각 이후: {args.since}",
        f"- 최상위 Run {len(rows)}개 (LangSmith API가 돌려준 값 그대로)",
        "",
        "| 시작 | 이름 | 상태 | Run ID | case_id | deep_agents |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        md = r["metadata"]
        lines.append(
            f"| {r['start_time']} | {r['name']} | {r['status']}{' (오류)' if r['error'] else ''} "
            f"| `{r['run_id']}` | {md.get('case_id', '')} | {md.get('deep_agents', '')} |"
        )
    (args.out / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)}개 Run을 {args.out / stem}.md 에 기록했어요.")
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
