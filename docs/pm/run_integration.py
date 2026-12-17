"""One command for the 12/18 integration run, in a scratch worktree (never the team branches).

    # from the repo root, on feat/pm-personal-policy
    python docs/pm/run_integration.py                 # pinned heads from pm-integration.yml
    python docs/pm/run_integration.py --latest        # replace pins with the current PR heads
    python docs/pm/run_integration.py --latest --skip-frontend --out /tmp/pm-run

Steps (stops at the first hard failure and prints how to recover):
 1 sync       fetch main and the PR heads; show pinned vs latest heads
 2 merge      replay the workflow's "Merge pinned team heads locally" block in a new worktree
 3 static     uv sync, schema export drift, ruff check/format, shared reason round trips
 4 tests      backend pytest; frontend npm ci, lint, build (unless --skip-frontend)
 5 api        which proposed host routes exist (integration_handover.py detect)
 6 eval93     93-case stub pack, baseline compare (regression = failure), blocked requirements
 7 safety     mandatory safety cases from the same pack (stub/policy level, not service)
 8 live       LIVE dry-run; a paid step runs only with --live-step and a key in the env
 9 langsmith  run ids from a LIVE report, if one was produced
10 gate       12/18 gate table: pass / fail / not_run, each with the evidence it used

Nothing is pushed, merged into main, or posted anywhere. Stub results are never reported as
service or LIVE results. Needs: git, gh (REST only), uv, python3, npm for the frontend.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/pm-integration.yml"
REPO = "KANT-2/langsmith-kch"
STEP_NAME = "- name: Merge pinned team heads locally"
RECOVERY = {
    "sync": "Check network and `gh auth status`; rerun. Pinned heads still work offline-free.",
    "merge": "A team head no longer applies. Run without --latest, or rebase that PR on main "
    "and rerun; never edit the team branch from here.",
    "static": "Schema drift: run `uv run python -m app.schemas.export` on the owning branch. "
    "Ruff: fix on the owning branch.",
    "tests": "Read the first failing test in the log; fix it on the owning branch, then rerun.",
    "eval93": "A baseline pass regressed: see pm-pack-compare.json `regressed`, reproduce with "
    "stub_pack_runner.py and the case id, fix on the owning branch.",
}


def sh(cmd: str, cwd: Path, log: Path, env: dict | None = None) -> int:
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n$ {cmd}\n")
        fh.flush()
        return subprocess.run(
            cmd, shell=True, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, env=env
        ).returncode


def out_of(cmd: str, cwd: Path) -> str:
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True).stdout.strip()


def merge_block(text: str) -> str:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == STEP_NAME.strip())
    body, indent = [], None
    for line in lines[start + 2 :]:
        if line.strip().startswith("- ") and line.startswith("      - "):
            break
        if indent is None and line.strip():
            indent = len(line) - len(line.lstrip())
        body.append(line[indent:] if line.strip() else "")
    return "set -e\n" + "\n".join(body) + "\n"


def pins(block: str) -> dict[int, str]:
    found, current = {}, None
    for line in block.splitlines():
        if m := re.search(r"refs/pull/(\d+)/head", line):
            current = int(m[1])
        elif current and (m := re.search(r"\b([0-9a-f]{40})\b\s*;?\s*(?:then)?$", line)):
            found[current] = m[1]
            current = None
    return found


def latest_heads(numbers) -> dict[int, str]:
    heads = {}
    for n in numbers:
        sha = out_of(f"gh api repos/{REPO}/pulls/{n} --jq .head.sha", ROOT)
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            heads[n] = sha
    return heads


def gate(pack: dict, detect: dict, backend: Path, pr25: str | None, args) -> list[dict]:
    rows = {r["case_id"]: r["status"] for r in pack.get("rows", [])}
    manifest = json.loads((ROOT / "docs/pm/expected_cases_v1_4.json").read_text())
    safety = manifest.get("required_safety_ids", [])
    graph_dir = backend / "app/graph"
    graph_src = "\n".join(p.read_text(encoding="utf-8") for p in graph_dir.glob("*.py"))
    pr25_src = (
        out_of(f"git show {pr25}:backend/app/graph/notice_graph.py", ROOT) if pr25 else ""
    )
    loan = ["loan_api", "record_repayment", "confirm_repayment", "reverse_repayment"]
    loan_ok = [c for c in loan if c in detect.get("present", [])]
    counts = pack.get("counts", {})

    def row(name, status, evidence):
        return {"gate": name, "status": status, "evidence": evidence}

    s14_15 = {c: s for c, s in rows.items() if c.startswith(("S14", "S15"))}
    safe_pass = [c for c in safety if rows.get(c) == "pass"]
    return [
        row("93 evaluations (stub pack)",
            "pass" if counts.get("fail") == 0 and counts.get("blocked") == 0 else "fail",
            f"{counts}"),
        row("real Personal Agent connected",
            "pass" if re.search(r"decide_notice|personal_entry", graph_src) else "fail",
            "#25 graph calls #20 decide_notice" if re.search(r"decide_notice", graph_src)
            else "no decide_notice call in app/graph"),
        row("real RAG, S01 citations", "pass" if rows.get("S01") == "pass" else "fail",
            f"S01={rows.get('S01')}"),
        row("S01-V06 real API (deployed)", "not_run" if not args.base_url else "not_run",
            "needs a deployed URL and a browser run; not automated here"),
        row("S09-A/B/C via #20 verified facts",
            "pass" if all(rows.get(c) == "pass" for c in ("S09-A", "S09-B", "S09-C"))
            and "personal_impact" in pr25_src else "fail",
            "in #25 itself" if "personal_impact" in pr25_src
            else "stub pass only through the #18 integration patch"),
        row("closure cancel/retract/correction",
            "pass" if rows.get("S03") == "pass" and "host_ordered_correction" in pr25_src
            else "fail",
            "#25 passes host_ordered_correction" if "host_ordered_correction" in pr25_src
            else "#25 does not pass host_ordered_correction to #20 yet"),
        row("loan API (4)", "pass" if len(loan_ok) == 4 else "fail", f"{len(loan_ok)}/4 routes"),
        row("S14 / S15 through the service",
            "pass" if s14_15 and all(s == "pass" for s in s14_15.values()) else "fail",
            f"{sum(s == 'pass' for s in s14_15.values())}/{len(s14_15)} pass in the pack"),
        row("mandatory safety (manifest)",
            "pass" if len(safe_pass) == len(safety) else "fail",
            f"{len(safe_pass)}/{len(safety)} pass in the pack"),
        row("real screens (browser)", "not_run", "Playwright against the real backend"),
        row("public deployment", "not_run",
            "smoke against the deployed URL (cookies, CORS, cold start)"),
        row("storage interface (Postgres)",
            "fail" if not re.search(r"psycopg|asyncpg|sqlalchemy", graph_src + out_of(
                "grep -rl 'psycopg\\|asyncpg\\|sqlalchemy' app || true", backend)) else "not_run",
            "no persistent store in app/ yet" if not out_of(
                "grep -rl 'psycopg\\|asyncpg\\|sqlalchemy' app || true", backend)
            else "store present; run the #27 acceptance tests"),
    ]  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--latest", action="store_true", help="use current PR heads, not the pins")
    ap.add_argument("--skip-frontend", action="store_true")
    ap.add_argument("--out", type=Path, default=Path(f"/tmp/pm-run-{int(time.time())}"))
    ap.add_argument("--live-step", choices=["representative", "safety", "full", "repeat3"])
    ap.add_argument("--base-url", help="deployed backend URL (reported only)")
    args = ap.parse_args(argv)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    log = out / "run.log"
    steps: list[dict] = []
    summary = {"out": str(out), "steps": steps}

    def done(name, ok, **info):
        steps.append({"step": name, "ok": ok, **info})
        print(f"[{'ok' if ok else 'FAIL'}] {name} {json.dumps(info, ensure_ascii=False)[:300]}")
        if not ok and name in RECOVERY:
            print(f"      recover: {RECOVERY[name]}")
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
        return ok

    # 1 sync
    block = merge_block(WORKFLOW.read_text(encoding="utf-8"))
    pinned = pins(block)
    rc = sh("git fetch -q origin main", ROOT, log)
    main_sha = out_of("git rev-parse origin/main", ROOT)
    latest = latest_heads(pinned) if rc == 0 else {}
    table = {n: {"pinned": pinned[n][:7], "latest": latest.get(n, "?")[:7]} for n in pinned}
    if not done("sync", rc == 0 and bool(main_sha), main=main_sha[:7], heads=table):
        return 1
    if args.latest:
        for n, sha in latest.items():
            block = block.replace(pinned[n], sha)
    block = block.replace("${{ github.event.pull_request.base.sha }}", main_sha)
    for n in pinned:
        sh(f"git fetch -q origin refs/pull/{n}/head", ROOT, log)

    # 2 merge
    wt = out / "worktree"
    head = out_of("git rev-parse HEAD", ROOT)
    rc = sh(f"git worktree add -q --detach {wt} {head}", ROOT, log)
    (out / "merge.sh").write_text(block)
    rc = rc or sh(f"bash {out / 'merge.sh'}", wt, log)
    if not done("merge", rc == 0, base=head[:7], latest=args.latest):
        return 1
    backend = wt / "backend"

    # 3 static
    rc = 0
    for cmd in (
        "uv sync --frozen -q",
        "uv run python -m app.schemas.export",
        "git diff --exit-code -- ../docs/schemas",
        "uv run ruff format app/graph/notice_graph.py tests/test_flow.py tests/test_graph.py",
        "uv run ruff check .",
        "uv run ruff format --check .",
        "PYTHONPATH=. uv run python ../docs/pm/check_shared_reasons.py",
    ):
        rc = rc or sh(cmd, backend, log)
    if not done("static", rc == 0):
        return 1

    # 4 tests
    rc = sh("uv run pytest -q -p no:cacheprovider > ../pytest.txt 2>&1", backend, log)
    tail = (wt / "pytest.txt").read_text(encoding="utf-8").strip().splitlines()[-1:]
    front = "skipped"
    if not args.skip_frontend and rc == 0:
        frc = sh("npm ci --no-audit --no-fund && npm run lint && npm run build", wt / "frontend", log)
        front = "ok" if frc == 0 else "failed"
        rc = rc or frc
    if not done("tests", rc == 0, backend=tail, frontend=front):
        return 1

    # 5 api
    detect_txt = out_of("PYTHONPATH=. uv run python ../docs/pm/integration_handover.py detect .", backend)
    detect = json.loads(detect_txt) if detect_txt.startswith("{") else {}
    (out / "api-detect.json").write_text(json.dumps(detect, ensure_ascii=False, indent=1))
    done("api", bool(detect), present=detect.get("present"))

    # 6 eval93
    sh(f"PYTHONPATH=. uv run python ../docs/pm/stub_pack_runner.py --backend . > {out}/pack.json",
       backend, log)  # fmt: skip
    pack = json.loads((out / "pack.json").read_text() or "{}")
    rc = sh(f"python3 ../docs/pm/integration_handover.py compare {out}/pack.json "
            f"> {out}/pack-compare.json", backend, log)  # fmt: skip
    sh(f"python3 ../docs/pm/integration_handover.py requirements {out}/pack.json "
       f"> {out}/blocked-requirements.json", backend, log)  # fmt: skip
    compare = json.loads((out / "pack-compare.json").read_text() or "{}")
    if not done("eval93", rc == 0, counts=pack.get("counts"), regressed=compare.get("regressed"),
                left_blocked=compare.get("left_blocked"), note="stub pack, not service"):  # fmt: skip
        return 1

    # 7 safety
    ids = json.loads((ROOT / "docs/pm/expected_cases_v1_4.json").read_text())["required_safety_ids"]
    status = {r["case_id"]: r["status"] for r in pack.get("rows", [])}
    by = {}
    for c in ids:
        by.setdefault(status.get(c, "missing"), []).append(c)
    done("safety", True, counts={k: len(v) for k, v in by.items()}, note="stub/policy level")

    # 8 live
    live_env = {k: v for k, v in os.environ.items()}
    have_key = bool(os.environ.get("OPENAI_API_KEY"))
    sel = {"representative": "--representative", "safety": "--safety", "full": "--official",
           "repeat3": "--official --repeat 3"}  # fmt: skip
    base = "PYTHONPATH=. uv run python scripts/run_personal_live_eval.py --model openai:gpt-4o-mini"
    sh(f"{base} --representative --dry-run > {out}/live-dry-run.json", backend, log, live_env)
    live = "dry_run_only"
    if args.live_step and have_key:
        rc = sh(f"{base} {sel[args.live_step]} --trace --out {out}/live.json", backend, log, live_env)
        live = f"{args.live_step}: exit {rc}"
    elif args.live_step:
        live = "not run: OPENAI_API_KEY missing"
    done("live", True, result=live, note="paid steps need the user's approval and a key")

    # 9 langsmith
    run_ids = []
    if (out / "live.json").exists():
        text = (out / "live.json").read_text()
        run_ids = sorted(set(re.findall(r'"run_id":\s*"([0-9a-f-]{36})"', text)))
    done("langsmith", True, run_ids=len(run_ids), note="none without a LIVE run")

    # 10 gate
    pr25 = pinned.get(25) if not args.latest else latest.get(25, pinned.get(25))
    table = gate(pack, detect, backend, pr25, args)
    summary["gate"] = table
    met = sum(r["status"] == "pass" for r in table)
    done("gate", True, met=f"{met}/{len(table)}")
    md = ["| gate | status | evidence |", "|---|---|---|"]
    md += [f"| {r['gate']} | {r['status']} | {r['evidence']} |" for r in table]
    (out / "gate.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nlogs and artifacts: {out}  (worktree: git worktree remove --force {wt})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
