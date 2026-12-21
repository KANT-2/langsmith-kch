"""Offline observation coverage only. Product failures stay visible in each report."""
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import subprocess
import sys

PM = Path(__file__).resolve().parent
BACKEND = PM.parents[1] / "backend"


def test_offline_evidence_coverage(tmp_path, capsys):
    manifest = (PM / "expected_cases_v1_4.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == "968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5"
    data = json.loads(manifest)
    required = set(data["required_case_ids"])
    safety = set(data["required_safety_ids"])
    assert len(required) == 93 and len(safety) == 38 and safety <= required

    def report(key, value):
        with capsys.disabled():
            print("RC79", key, json.dumps(value, ensure_ascii=False), flush=True)

    def run(*args):
        env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "SYSTEMROOT") if k in os.environ}
        env.update(OPENAI_API_KEY="", LANGSMITH_API_KEY="", LANGSMITH_TRACING="false",
                   DATABASE_URL="", PYTHONUTF8="1", PYTHONPATH=str(BACKEND))
        return subprocess.run([sys.executable, *args], cwd=BACKEND, env=env,
                              text=True, capture_output=True, timeout=180)

    for mode, name in (("stub", "stub_pack_runner"), ("tcp", "api_acceptance_v14"),
                       ("smoke", "service_smoke")):
        r = run(str(PM / (name + ".py")), "--backend", ".")
        report(mode + "_exit", r.returncode)
        assert r.stdout.strip(), r.stderr[-600:]
        result = json.loads(r.stdout)
        if mode == "smoke":
            report(mode, Counter(row["status"] for row in result["results"]))
            continue
        rows = result["rows"]
        by_id = {row.get("case_id", row.get("id")): row for row in rows}
        assert len(rows) == len(required) and set(by_id) == required
        report(mode + "_all", Counter(row["status"] for row in rows))
        report(mode + "_safety", Counter(by_id[i]["status"] for i in safety))
        report(mode + "_failed", {i: v.get("mismatches", []) for i,v in by_id.items()
                                  if v["status"] in ("fail","execution_error")})
        report(mode + "_gaps", {i: v.get("missing", v.get("unobserved", [])) for i,v in by_id.items()
                                if i in safety and v["status"] != "pass"})
        report(mode + "_passed_ids", [i for i,v in by_id.items() if v["status"] == "pass"])
        if mode == "tcp":
            report("named", {k: v["passed"] for k,v in result["named_checks"].items()})
    r = run("-m", "scripts.p0_repro.run_all")
    report("p0", [line for line in r.stdout.splitlines() if line.startswith("=>")])
    assert r.returncode == 0, r.stderr[-600:]
    r = run("-m", "scripts.submission_scenarios", "--out", str(tmp_path))
    report("scenario_exit", r.returncode)
    files = list(tmp_path.glob("scenarios-*.json"))
    assert len(files) == 1, r.stderr[-600:]
    scenes = json.loads(files[0].read_text(encoding="utf-8"))["results"]
    report("scenes", {x["id"]:x["status"] for x in scenes})
    r = run("scripts/run_personal_live_eval.py", "--representative", "--dry-run",
            "--model", "openai:gpt-4o-mini", "--max-cost-usd", "5")
    report("dry_run_exit", r.returncode)
    dry = json.loads(r.stdout)
    report("dry_run_refusals", dry["cost"]["refusals"])
    assert r.returncode == 2 and not dry["ready_for_live"]
    assert dry["passed"] is None and "provider_key_missing" in dry["cost"]["refusals"]
