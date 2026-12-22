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
service or LIVE results. Needs: git, uv, python3, npm for the frontend.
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
    "sync": "Check Git remote access and rerun; --latest never silently falls back to pins.",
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
        ref = f"refs/pull/{n}/head"
        sha = out_of(f"git ls-remote --exit-code origin {ref}", ROOT).split()
        if len(sha) == 2 and sha[1] == ref and re.fullmatch(r"[0-9a-f]{40}", sha[0]):
            heads[n] = sha[0]
    return heads


def safety_summary(ids, rows):
    by = {}
    for case_id in ids:
        values = [row.get("status") for row in rows if row.get("case_id") == case_id]
        status = values[0] if len(values) == 1 else "duplicate" if values else "missing"
        by.setdefault(status or "missing", []).append(case_id)
    return len(set(ids)) == len(ids) and set(by) == {"pass"}, by


def missing_keys(env):
    missing = []
    if not env.get("OPENAI_API_KEY", "").strip():
        missing.append("OPENAI_API_KEY")
    if not any(env.get(k, "").strip() for k in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY")):
        missing.append("LANGSMITH_API_KEY")
    return missing


def safety_gate(pack: dict, manifest: dict) -> tuple[str, str]:
    """Release gate for the 38 mandatory safety cases from this run's rows only."""
    ids = manifest.get("required_safety_ids", [])
    rows = pack.get("rows", [])
    ok, by = safety_summary(ids, rows)
    if not ids:
        return "fail", "required_safety_ids missing from manifest"
    counts = {k: len(v) for k, v in by.items()}
    if by.get("fail") or by.get("execution_error"):
        return "fail", f"mandatory safety failed: {counts}"
    if ok:
        full = (pack.get("full_acceptance") or {}).get("status") == "complete"
        scope = str(pack.get("scope", ""))
        if full and scope == "service":
            return "pass", f"{len(ids)}/{len(ids)} mandatory safety cases passed (service)"
        return "not_run", (
            f"{len(ids)}/{len(ids)} passed at stub/policy level; "
            "this does not clear the service safety gate"
        )
    return "not_run", f"mandatory safety not cleared: {counts}"


def gate(pack: dict, detect: dict, manifest: dict | None = None) -> list[dict]:
    # Source inspection and stub results are leads, never release evidence.
    present = set(detect.get("present", []))
    required = {"loan_api", "record_repayment", "confirm_repayment", "reverse_repayment"}
    loan_count = len(required & present)
    counts = pack.get("counts", {})
    safety_status, safety_evidence = (
        safety_gate(pack, manifest)
        if manifest is not None
        else ("not_run", "stub and partial HTTP never clear this")
    )
    return [
        {"gate": name, "status": status, "evidence": evidence}
        for name, status, evidence in (
            ("93 evaluations (service)", "not_run", f"stub comparison only: {counts}"),
            ("real Personal Agent connected", "not_run", "needs runtime decision evidence"),
            ("real RAG, S01 citations", "not_run", "needs runtime citation provenance"),
            ("S01-V06 real API (deployed)", "not_run", "local HTTP is not deployed"),
            ("S09-A/B/C via #20 verified facts", "not_run", "needs unmodified candidate API"),
            ("closure cancel/retract/correction", "not_run", "needs actual lifecycle assertions"),
            ("loan API (4)", "fail" if loan_count < 4 else "not_run",
             f"{loan_count}/4 routes detected; route existence is not acceptance"),
            ("S14 / S15 through the service", "not_run", "needs end-to-end service runs"),
            ("mandatory safety (service)", safety_status, safety_evidence),
            ("real screens (browser)", "not_run", "needs Playwright evidence"),
            ("public deployment", "not_run", "needs hosted smoke evidence"),
            ("storage interface (Postgres)", "not_run", "needs restart and concurrency evidence"),
        )
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--latest", action="store_true", help="use current PR heads, not the pins")
    ap.add_argument("--skip-frontend", action="store_true")
    ap.add_argument("--unpatched", action="store_true", help="run without the proposed notice patch")
    ap.add_argument("--out", type=Path, default=Path(f"/tmp/pm-run-{int(time.time())}"))
    ap.add_argument("--live-step", choices=["representative", "safety", "full", "repeat3"])
    ap.add_argument("--base-url", help="deployed backend URL (reported only)")
    ap.add_argument("--budget-ledger", type=Path, help="shared SQLite campaign budget file")
    ap.add_argument("--max-cost-usd", type=float, default=5.0)
    args = ap.parse_args(argv)

    if args.live_step and not args.budget_ledger:
        ap.error("--live-step requires a shared --budget-ledger")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    log = out / "run.log"
    steps: list[dict] = []
    summary = {"out": str(out), "steps": steps}

    def done(name, ok, **info):
        steps.append({"step": name, "ok": ok, **info})
        label = "SKIP" if ok is None else "ok" if ok else "FAIL"
        print(f"[{label}] {name} {json.dumps(info, ensure_ascii=False)[:300]}")
        if ok is False and name in RECOVERY:
            print(f"      recover: {RECOVERY[name]}")
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
        return ok

    # 1 sync
    block = merge_block(WORKFLOW.read_text(encoding="utf-8"))
    pinned = pins(block)
    rc = sh("git fetch -q origin main", ROOT, log)
    main_sha = out_of("git rev-parse origin/main", ROOT)
    latest = latest_heads(pinned) if rc == 0 and args.latest else {}
    table = {n: {"pinned": pinned[n][:7], "latest": latest.get(n, "?")[:7]} for n in pinned}
    if not done("sync", rc == 0 and bool(main_sha)
                and (not args.latest or latest.keys() == pinned.keys()),
                main=main_sha[:7], heads=table):
        return 1
    if args.latest:
        for n, sha in latest.items():
            block = block.replace(pinned[n], sha)
    if args.unpatched:
        block = block.replace("python docs/pm/apply_notice_integration.py", ":")
    summary["candidate"] = "unpatched" if args.unpatched else "pm_proposed_patch"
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

    http_report = out / "http.json"
    rc = sh(f"uv run python ../docs/pm/service_smoke.py --backend . > {http_report}", backend, log)
    results = json.loads(http_report.read_text(encoding="utf-8") or "{}").get("results", [])
    summary["local_http"] = {
        k: sum(r.get("status") == k for r in results) for k in ("pass", "fail", "blocked")
    }
    done("local_http", rc == 0, exit=rc, counts=summary["local_http"],
         note="partial local ASGI HTTP; scripted model/component rows are labeled per case")

    # 6 eval93
    pack_rc = sh(f"PYTHONPATH=. uv run python ../docs/pm/stub_pack_runner.py --backend . > {out}/pack.json",
       backend, log)  # fmt: skip
    pack = json.loads((out / "pack.json").read_text() or "{}")
    rc = sh(f"python3 ../docs/pm/integration_handover.py compare {out}/pack.json "
            f"> {out}/pack-compare.json", backend, log)  # fmt: skip
    sh(f"python3 ../docs/pm/integration_handover.py requirements {out}/pack.json "
       f"> {out}/blocked-requirements.json", backend, log)  # fmt: skip
    compare = json.loads((out / "pack-compare.json").read_text() or "{}")
    manifest = json.loads((ROOT / "docs/pm/expected_cases_v1_4.json").read_text(encoding="utf-8"))
    rows = pack.get("rows", [])
    all_ok, _ = safety_summary(manifest["required_case_ids"], rows)
    eval_rc = rc or pack_rc or int(not all_ok)
    done("eval93", eval_rc == 0, counts=pack.get("counts"), regressed=compare.get("regressed"),
         left_blocked=compare.get("left_blocked"), note="stub pack, not service")

    # 7 safety
    safety_ok, by = safety_summary(manifest["required_safety_ids"], rows)
    done("safety", safety_ok, counts={k: len(v) for k, v in by.items()}, cases=by,
         note="stub/policy level only")

    # 8 live
    live_env = {k: v for k, v in os.environ.items()}
    missing = missing_keys(live_env)
    have_key = not missing
    sel = {"representative": "--representative", "safety": "--safety", "full": "--official",
           "repeat3": "--official --repeat 3"}  # fmt: skip
    base = ("PYTHONPATH=. uv run python scripts/run_personal_live_eval.py --model openai:"
            + os.environ.get("OPENAI_MODEL", "gpt-6-luna"))
    dry_rc = sh(f"{base} --representative --dry-run > {out}/live-dry-run.json", backend, log, live_env)
    live = "dry_run_only"
    live_rc = dry_rc
    if dry_rc:
        live = "dry run failed"
    elif args.live_step and have_key:
        from shlex import quote

        evidence = out / "live.json"
        if evidence.exists():
            raise RuntimeError("Refuse to overwrite an earlier LIVE report: choose a new --out")
        ledger = quote(str(args.budget_ledger.resolve()))
        live_rc = sh(
            f"{base} {sel[args.live_step]} --trace --verify-runs --budget-ledger {ledger} "
            f"--max-cost-usd {args.max_cost_usd} --out {quote(str(evidence))}",
            backend, log, live_env,
        )
        live = f"{args.live_step}: exit {live_rc}"
    elif args.live_step:
        live_rc = 3
        live = "not run: missing " + ", ".join(missing)
    done("live", not live_rc if args.live_step or live_rc else None, result=live,
         note="dry run alone provides no LIVE evidence")

    # 9 langsmith: only count fetched unique rows from this run's verified report.
    trace_report = {}
    if args.live_step and not dry_rc and have_key and (out / "live.json").exists():
        trace_report = json.loads((out / "live.json").read_text()).get("langsmith_runs", {})
    trace_verified = (
        bool(trace_report.get("rows"))
        and trace_report.get("rows_without_run_id") == 0
        and trace_report.get("verified") == trace_report.get("reported") == trace_report["rows"]
        and not trace_report.get("missing")
        and trace_report.get("mismatched") == []
    )
    done(
        "langsmith", bool(trace_verified) if args.live_step else None,
        verified=bool(trace_verified), run_ids=trace_report.get("verified", 0),
        note="unverified without a read-back of each LIVE trace",
    )

    # 10 gate
    table = gate(pack, detect, manifest)
    summary["gate"] = table
    summary["release_blocked"] = bool(
        eval_rc or summary["local_http"]["fail"] or not safety_ok or live_rc
        or (args.live_step and not trace_verified)
        or any(row["status"] == "fail" for row in table)
    )
    met = sum(r["status"] == "pass" for r in table)
    done("gate", not summary["release_blocked"], met=f"{met}/{len(table)}")
    md = ["| gate | status | evidence |", "|---|---|---|"]
    md += [f"| {r['gate']} | {r['status']} | {r['evidence']} |" for r in table]
    (out / "gate.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nlogs and artifacts: {out}  (worktree: git worktree remove --force {wt})")
    return int(summary["release_blocked"])


if __name__ == "__main__":
    sys.exit(main())
