"""Partial v1.4 acceptance on an isolated localhost TCP API. No provider calls.

Run with the candidate backend's Python environment. Writes a JSON report to stdout.
Unobserved effects stay blocked; an observed contradiction always remains a failure.
"""
import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path


from result_check import compare

HERE = Path(__file__).parent
MANIFEST = HERE / "expected_cases_v1_4.json"
INPUTS = HERE / "service_smoke_inputs.json"
STEPS = r'''
from app.main import app
from app.agents.request_writer import write_requests
from app.graph.writer import template_writer
from app.schemas import Route
from contextlib import asynccontextmanager
from pathlib import Path

def writer(inp):
    def generate(_messages):
        out = template_writer(inp).output
        for d in out.drafts:
            # Keep the incomplete-approval control. Select only retrieved evidence for this route.
            d.citation_ids = [c.citation_id for c in inp.citations
                              if c.citation_id.startswith(d.route.value + "/")]
            for key in ("unused_value", "remaining_installment_principal"):
                amount = getattr(inp.case.money, key)
                if amount is not None:
                    d.body = d.body.replace(f"{amount:,}원", "{{" + key + "}}")
            if inp.pass_record.pass_id == "writer-fail" and d.route == Route.BUSINESS:
                remaining = inp.pass_record.contract.total_sessions - inp.pass_record.usage.used_sessions
                d.body = d.body.replace(f"{remaining}회", "99회")
        return out
    return write_requests(inp, generate)

previous = app.router.lifespan_context
@asynccontextmanager
async def start(a):
    async with previous(a):
        a.state.writer = writer
        yield
app.router.lifespan_context = start
'''


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def start(backend, root):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    child = root / "launch"
    child.mkdir()
    (child / "pm_v14_app.py").write_text(STEPS)
    env = dict(os.environ)
    for k in ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "ANTHROPIC_API_KEY",
              "OPENAI_API_BASE", "OPENAI_BASE_URL", "LANGCHAIN_ENDPOINT"):
        env[k] = ""
    env.update(
        DATABASE_URL="",
        PRODUCTION_MODE="false",
        PYTHONPATH=os.pathsep.join((str(child), str(backend))),
        FIXTURES_DIR=str(root / "fixtures"),
        ALLOW_INCOMPLETE_APPROVAL="false",
        STUB_STEP_DELAY_S="0",
        SESSION_CREATE_LIMIT="100",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    with (root / "server.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "pm_v14_app:app", "--host", "127.0.0.1",
             "--port", str(port)], cwd=backend, env=env, stdout=log, stderr=log
        )
    return process, f"http://127.0.0.1:{port}"


def matrix(expected, evidence):
    by_id = {row["id"]: row for row in expected["cases"]}
    result = []
    for case_id in expected["required_case_ids"]:
        case = by_id[case_id]
        facts = evidence.get(case_id)
        if not facts:
            result.append({"id": case_id, "status": "blocked", "reason": "no executable assertion for this fixture"})
            continue
        issues = compare(case, facts["actual"])
        # A missing observation is neither a success nor a behavioral contradiction.
        absent = [
            x for x in issues
            if x.endswith((": missing", ": missing observation")) or (
                x == "verified_citations: missing or invalid"
                and "verified_citations" not in facts["actual"]
            )
        ]
        wrong = [x for x in issues if x not in absent]
        status = "fail" if wrong else "blocked" if absent or not facts["full_scope"] else "pass"
        result.append({"id": case_id, "status": status, "mismatches": wrong,
                       "unobserved": absent, "evidence": facts["actual"],
                       "full_scope": facts["full_scope"],
                       "observed_reasons": facts.get("observed_reasons")})
    return result


def verified_ids(backend, fixture, drafts):
    """Recheck returned quotes against the candidate corpus and contract, outside the server."""
    verify = r"""
import json, sys
from app.schemas import Citation, Pass
from app.rag.search import today_kst
from app.verify.citations import (
    FileCorpus, ContractCorpus, default_sources_dir, contract_source_id, validate_citations,
)
fixture, drafts = json.load(sys.stdin)
p = Pass.model_validate(fixture)
files, contract = FileCorpus(default_sources_dir()), ContractCorpus.from_pass(p)
seen = {}
for draft in drafts:
    for row in draft.get("citations", []):
        c = Citation.model_validate(row)
        if not c.citation_id.startswith(draft["route"] + "/"):
            raise ValueError("Citation route mismatch")
        corpus = contract if c.source_id == contract_source_id(p.pass_id) else files
        if not validate_citations([c], as_of=today_kst(), corpus=corpus).passed:
            raise ValueError("Quote did not match original source")
        seen.setdefault((c.source_id, c.article, c.quote), c.citation_id)
print(json.dumps(sorted(set(seen.values()))))
"""
    return json.loads(subprocess.check_output(
        [sys.executable, "-c", verify], cwd=backend,
        input=json.dumps([fixture, drafts]), text=True,
    ))


def execute(backend, root):
    import httpx

    inputs = json.loads(INPUTS.read_text())
    fixture = json.loads((backend / "tests/fixtures/pass_user_a.json").read_text())
    (root / "fixtures").mkdir()
    for key in ("pass-a", "writer-fail"):
        (root / "fixtures" / f"{key}.json").write_text(
            json.dumps({**fixture, "pass_id": key}, ensure_ascii=False)
        )
    process, base = start(backend, root)
    evidence, checks = {}, {}

    def wait_ready():
        with httpx.Client(base_url=base, trust_env=False, timeout=1) as client:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Candidate launcher exited; see local server.log")
                try:
                    response = client.get("/health")
                except httpx.HTTPError:
                    time.sleep(.1)
                    continue
                data = response.json()
                if response.status_code != 200 or data.get("openai_configured") is not False or data.get("langsmith_tracing") is not False:
                    raise RuntimeError("Refusing to run against a configured provider")
                return
        raise TimeoutError("Candidate API did not become healthy")

    def get(c, path):
        r = c.get(path)
        r.raise_for_status()
        return r.json()

    def notice(c, data):
        outbox_before = get(c, "/api/outbox")
        r = c.post("/api/notices", json=data)
        r.raise_for_status()
        ids = r.json()
        stream = c.get(ids["stream_url"])
        stream.raise_for_status()
        event_names = [line[7:] for line in stream.text.splitlines() if line.startswith("event: ")]
        if not event_names or event_names[-1] != "case.done":
            raise RuntimeError("Missing complete case event")
        case = get(c, ids["case_url"])
        drafts = get(c, ids["case_url"] + "/drafts")
        outbox_after = get(c, "/api/outbox")
        if not all(isinstance(x, list) for x in (outbox_before, outbox_after, drafts)):
            raise RuntimeError("Expected actual list responses")
        if {d["draft_id"] for d in drafts} != set(case["draft_ids"]):
            raise RuntimeError("Draft list and case identifiers diverge")
        delta = len(outbox_after) - len(outbox_before)
        if delta < 0 or any(item not in outbox_after for item in outbox_before):
            raise RuntimeError("Notice dropped prior outbox entries")
        return ids, case, drafts, delta

    def record(case_id, actual, observed_case=None):
        # Keep auxiliary named-check observations untouched: they are compared
        # against their own immutable contract after this evidence is recorded.
        captured = dict(actual)
        evidence[case_id] = {"actual": captured, "full_scope": False}
        if observed_case is not None:
            reasons = observed_case["reasons"]
            evidence[case_id]["observed_reasons"] = list(reasons)
            if isinstance(reasons, list) and len(reasons) == 1:
                captured["reason"] = reasons[0]

    @contextmanager
    def session():
        with httpx.Client(base_url=base, trust_env=False, timeout=20) as c:
            r = c.post("/api/session")
            r.raise_for_status()
            yield c

    try:
        wait_ready()
        with httpx.Client(base_url=base, trust_env=False, timeout=20) as anonymous:
            response = anonymous.get("/api/passes")
            auth_code = response.status_code
            record("AUTH-01", {"decision": None, "observations": {"http_status": auth_code}})
            checks["AUTH-01"] = {"status": auth_code}
        with session() as c:
            ids, case, drafts, outbox = notice(c, inputs["closure"])
            amounts = case["money"]
            actual = {"decision": case["decision"], "observations": {
                "unused_value": amounts["unused_value"], "remaining_installment_principal": amounts["remaining_installment_principal"],
                "draft_routes": sorted(d["route"] for d in drafts),
            }, "delta": {"artifact": len(drafts), "outbox": outbox}}
            actual["verified_citations"] = verified_ids(backend, fixture, drafts)
            record("S01", actual, case)
            if not drafts:
                raise RuntimeError("Positive writer control did not produce drafts")
            old = "/api/drafts/" + drafts[0]["draft_id"]
            with session() as unrelated_session:
                inaccessible = unrelated_session.get(ids["case_url"])
                outbox_count = len(get(unrelated_session, "/api/outbox"))
                record("AUTH-02", {"decision": None, "observations": {
                    "http_status": inaccessible.status_code}, "delta": {"outbox": outbox_count}})
                checks["AUTH-02"] = {"status": inaccessible.status_code, "outbox": outbox_count}
            strict = c.post(old + "/approve")
            checks["S01_strict"] = {"status": strict.status_code, "error": strict.json().get("error"), "outbox": len(get(c, "/api/outbox"))}
            _, duplicate, dd, delta = notice(c, {**inputs["closure"], "channel": "sms"})
            record("S02", {"decision": duplicate["decision"], "delta": {"artifact": len(dd), "outbox": delta}}, duplicate)
            _, corrected, _, delta = notice(c, {**inputs["correction"], "corrects_notice_id": ids["notice_id"]})
            stale = c.post(old + "/approve")
            checks["S03_stale"] = {"supersedes": corrected["supersedes_case_id"] == case["case_id"],
                                   "status": stale.status_code, "error": stale.json().get("error"),
                                   "outbox": len(get(c, "/api/outbox"))}
            record("S03", {"decision": corrected["decision"], "delta": {"outbox": delta}}, corrected)
        for item in inputs["suspension_tests"]:
            with session() as c:
                _, case, drafts, delta = notice(c, {**inputs["closure"], "body": item["body"]})
                facts = {"decision": case["decision"], "delta": {"artifact": len(drafts), "outbox": delta}}
                record(item["id"], facts, case)
                checks[item["id"]] = {**facts, "reasons": case["reasons"]}
        with session() as c:
            _, _, drafts, _ = notice(c, inputs["closure"])
            target = "/api/drafts/" + drafts[0]["draft_id"]
            rejected = c.post(target + "/reject")
            approve_again = c.post(target + "/approve")
            outbox_count = len(get(c, "/api/outbox"))
            checks["S07_reject"] = {
                "reject_status": rejected.status_code, "approve_status": approve_again.status_code,
                "error": approve_again.json().get("error"), "outbox": outbox_count,
            }
            record("S07", {"delta": {"outbox": outbox_count}})
        with session() as c:
            _, case, drafts, delta = notice(c, {**inputs["closure"], "pass_id": "writer-fail"})
            checks["S01-V06"] = {"decision": case["decision"], "reasons": case["reasons"],
                                 "drafts": len(drafts), "outbox_delta": delta}
        return evidence, checks
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend", required=True, type=Path)
    args = p.parse_args()
    backend = args.backend.resolve()
    manifest = json.loads(MANIFEST.read_text())
    with tempfile.TemporaryDirectory() as directory:
        evidence, checks = execute(backend, Path(directory))
    rows = matrix(manifest, evidence)
    checks_expected = {
        "AUTH-01": {"status": 401},
        "AUTH-02": {"status": 404, "outbox": 0},
        "S07_reject": {"reject_status": 200, "approve_status": 409, "error": "rejected", "outbox": 0},
        "S01_strict": {"status": 409, "error": "incomplete", "outbox": 0},
        "S03_stale": {"supersedes": True, "status": 409, "error": "stale", "outbox": 0},
        "S01-V06": {"decision": "HOLD", "reasons": ["execution_failed"], "drafts": 0, "outbox_delta": 0},
    }
    for case_id, decision, reason in (
        ("S09-A", "SILENT", "short_suspension_no_impact"),
        ("S09-B", "ACTION", "suspension_affects_agreement"),
        ("S09-C", "HOLD", "impact_unknown"),
    ):
        checks_expected[case_id] = {"decision": decision, "reasons": [reason],
                                    "delta": {"artifact": 0, "outbox": 0}}
    outcomes = {key: {"passed": checks.get(key) == expected, "observed": checks.get(key)}
                for key, expected in checks_expected.items()}
    provenance = {}
    for path in ("app/graph/notice_graph.py", "app/agents/request_writer.py", "app/agents/personal_impact.py"):
        provenance[path] = sha256((backend / path).read_bytes())
    counts = dict(Counter(r["status"] for r in rows))
    print(json.dumps({
        "scope": "real localhost TCP; rules classifier, scripted writer, memory store; no external calls",
        "candidate_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=backend, text=True).strip(),
        "working_tree_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=backend, text=True).strip()),
        "candidate_files_sha256": provenance, "manifest_sha256": sha256(MANIFEST.read_bytes()),
        "counts": counts, "safety_counts": dict(Counter(r["status"] for r in rows if r["id"] in manifest["required_safety_ids"])),
        "named_checks": outcomes, "rows": rows,
    }, ensure_ascii=False, indent=2))
    return 1 if counts.get("fail") or not all(x["passed"] for x in outcomes.values()) else 3 if counts.get("blocked") else 0


if __name__ == "__main__":
    raise SystemExit(main())
