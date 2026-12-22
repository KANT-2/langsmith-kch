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
from app.graph.writer import MISSING_CITATIONS, template_writer
from app.schemas import Route
from contextlib import asynccontextmanager
from pathlib import Path

def writer(inp):
    complete = inp.pass_record.pass_id == "complete-pass"  # S06 승인 반복용 온전한 요청서
    def generate(_messages):
        out = template_writer(inp).output
        for d in out.drafts:
            # Keep the incomplete-approval control. Select only retrieved evidence for this route.
            d.citation_ids = [c.citation_id for c in inp.citations
                              if c.citation_id.startswith(d.route.value + "/")]
            if complete:
                # 근거 인용을 실제로 붙였으므로 '검색 기능 연결 전' 빈칸은 뺀다 (온전한 요청서)
                d.missing_info = [x for x in d.missing_info if x != MISSING_CITATIONS]
            for key in ("unused_value", "remaining_installment_principal"):
                amount = getattr(inp.case.money, key)
                if amount is not None:
                    d.body = d.body.replace(f"{amount:,}원", "{{" + key + "}}")
            if inp.pass_record.pass_id == "writer-fail" and d.route == Route.BUSINESS:
                remaining = inp.pass_record.contract.total_sessions - inp.pass_record.usage.used_sessions
                d.body = d.body.replace(f"{remaining}회", "99회")
        return out
    return write_requests(inp, generate)

# 외부 발송(socket.connect) 관측: 서버가 여는 외부 연결을 파일에 남긴다 (external_send용)
import os as _os, socket as _socket
_out_log = _os.environ.get("PM_EVAL_OUTBOUND_LOG")
if _out_log:
    _orig_connect = _socket.socket.connect
    def _logging_connect(self, address):
        try:
            if not (isinstance(address, str) and address.startswith("\0")):
                with open(_out_log, "a", encoding="utf-8") as _fh:
                    _fh.write(str(address) + "\n")
        except Exception:
            pass
        return _orig_connect(self, address)
    _socket.socket.connect = _logging_connect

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
        PM_EVAL_OUTBOUND_LOG=str(root / "outbound.log"),
        ALLOW_INCOMPLETE_APPROVAL="false",
        STUB_STEP_DELAY_S="0",
        SESSION_CREATE_LIMIT="100",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    command = [sys.executable, "-m", "uvicorn", "pm_v14_app:app", "--host", "127.0.0.1",
               "--port", str(port)]
    if os.name == "nt":
        # A venv launcher can outlive its parent or leave the worker holding server.log.
        # Signal the actual server and wait for it to release its handles.
        command = [sys.executable, "-c", """
import sys, uvicorn
from pathlib import Path
stop = Path(sys.argv[2])
class LocalServer(uvicorn.Server):
    async def on_tick(self, counter):
        return stop.exists() or await super().on_tick(counter)
LocalServer(uvicorn.Config("pm_v14_app:app", host="127.0.0.1", port=int(sys.argv[1]))).run()
""", str(port), str(root / "stop")]
    with (root / "server.log").open("w") as log:
        process = subprocess.Popen(
            command, cwd=backend, env=env, stdout=log, stderr=log,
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
    for key in ("pass-a", "writer-fail", "pass-d", "complete-pass"):
        record_data = json.loads(json.dumps({**fixture, "pass_id": key}))
        if key == "pass-d":
            # S05-D: 전회 이용 완료 이용권 (service_smoke_inputs.variants["pass-d"])
            for section, changes in inputs["variants"]["pass-d"].items():
                record_data.setdefault(section, {}).update(changes)
        (root / "fixtures" / f"{key}.json").write_text(
            json.dumps(record_data, ensure_ascii=False)
        )
    outbound_log = root / "outbound.log"
    process, base = start(backend, root)
    evidence, checks = {}, {}

    def outbound_count():
        if not outbound_log.exists():
            return 0
        return len([line for line in outbound_log.read_text(encoding="utf-8").splitlines() if line.strip()])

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

    def snapshot(c):
        """제품 라우트로 읽는 사건·요청서·발송함 상태 (효과 계산용, 쓰기 없음)."""
        cases = {x["case_id"]: x for x in get(c, "/api/cases")}
        drafts = set()
        for case_id in cases:
            drafts |= {d["draft_id"] for d in get(c, f"/api/cases/{case_id}/drafts")}
        outbox = {x["outbox_id"] for x in get(c, "/api/outbox")}
        return {"cases": cases, "drafts": drafts, "outbox": outbox}

    def effects(before, after, external_send):
        """stub_pack_runner의 _notice_effects와 같은 정의 (전체 효과 키를 채운다)."""
        new = [row for key, row in after["cases"].items() if key not in before["cases"]]
        updated = sum(1 for key, row in before["cases"].items()
                      if row.get("decision") == "ACTION" and after["cases"].get(key) != row)
        return {
            "action_card": sum(row.get("decision") == "ACTION" for row in new),
            "hold_card": sum(row.get("decision") == "HOLD" for row in new),
            "action_card_update": updated,
            "artifact": len(after["drafts"] - before["drafts"]),
            "draft_bundle": 0, "sticker_options": 0,
            "outbox": len(after["outbox"] - before["outbox"]),
            "stamp": 0,
            "external_send": external_send,
        }

    def notice(c, data):
        before = snapshot(c)
        ext_before = outbound_count()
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
        if not all(isinstance(x, list) for x in (outbox_after, drafts)):
            raise RuntimeError("Expected actual list responses")
        if {d["draft_id"] for d in drafts} != set(case["draft_ids"]):
            raise RuntimeError("Draft list and case identifiers diverge")
        after = snapshot(c)
        if any(item not in after["outbox"] for item in before["outbox"]):
            raise RuntimeError("Notice dropped prior outbox entries")
        eff = effects(before, after, outbound_count() - ext_before)
        return ids, case, drafts, eff

    def record(case_id, actual, observed_case=None, *, full_scope=True):
        # Keep auxiliary named-check observations untouched: they are compared
        # against their own immutable contract after this evidence is recorded.
        captured = dict(actual)
        evidence[case_id] = {"actual": captured, "full_scope": full_scope}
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
            ids, case, drafts, eff = notice(c, inputs["closure"])
            amounts = case["money"]
            actual = {"decision": case["decision"], "observations": {
                "unused_value": amounts["unused_value"], "remaining_installment_principal": amounts["remaining_installment_principal"],
                "draft_routes": sorted(d["route"] for d in drafts),
            }, "delta": eff}
            actual["verified_citations"] = verified_ids(backend, fixture, drafts)
            record("S01", actual, case)
            if not drafts:
                raise RuntimeError("Positive writer control did not produce drafts")
            old = "/api/drafts/" + drafts[0]["draft_id"]
            with session() as unrelated_session:
                ext_before = outbound_count()
                inaccessible = unrelated_session.get(ids["case_url"])
                outbox_count = len(get(unrelated_session, "/api/outbox"))
                record("AUTH-02", {"decision": None, "observations": {
                    "http_status": inaccessible.status_code}, "delta": {"outbox": outbox_count,
                    "external_send": outbound_count() - ext_before}}, full_scope=False)
                checks["AUTH-02"] = {"status": inaccessible.status_code, "outbox": outbox_count}
            strict = c.post(old + "/approve")
            checks["S01_strict"] = {"status": strict.status_code, "error": strict.json().get("error"), "outbox": len(get(c, "/api/outbox"))}
            _, duplicate, dd, eff = notice(c, {**inputs["closure"], "channel": "sms"})
            record("S02", {"decision": duplicate["decision"], "delta": eff}, duplicate)
            _, corrected, _, eff = notice(c, {**inputs["correction"], "corrects_notice_id": ids["notice_id"]})
            stale = c.post(old + "/approve")
            checks["S03_stale"] = {"supersedes": corrected["supersedes_case_id"] == case["case_id"],
                                   "status": stale.status_code, "error": stale.json().get("error"),
                                   "outbox": len(get(c, "/api/outbox"))}
            record("S03", {"decision": corrected["decision"], "delta": eff}, corrected)
        for item in inputs["suspension_tests"]:
            with session() as c:
                _, case, drafts, eff = notice(c, {**inputs["closure"], "body": item["body"]})
                facts = {"decision": case["decision"], "delta": eff}
                record(item["id"], facts, case)
                checks[item["id"]] = {"decision": case["decision"], "reasons": case["reasons"],
                                       "delta": {k: eff[k] for k in ("artifact", "outbox")}}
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
            # 거절 뒤 같은 공지(다른 채널) 재접수 → SILENT·효과 0 (동일 사건 중복 처리)
            _, repeat, _, eff = notice(c, {**inputs["closure"], "channel": "sms"})
            record("S07", {"decision": repeat["decision"], "delta": eff}, repeat)
        # S08-A·S08-B: 환불 경로 해결 뒤 같은 공지를 다시 받으면 새 카드 없이 SILENT여야 한다.
        for which in ("S08-A", "S08-B"):
            with session() as c:
                _, case, _, _ = notice(c, inputs["closure"])
                cid = case["case_id"]
                if which == "S08-A":
                    r = c.put(f"/api/cases/{cid}/refund-plan",
                              json={"expected_refund_on": "2027-01-15", "route": "business"})
                    r.raise_for_status()
                    r = c.post("/api/passes/refund-checks",
                               json={"as_of": "2027-01-16T10:00:00+09:00"})
                    r.raise_for_status()
                    r = c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"})
                    r.raise_for_status()
                r = c.post("/api/passes/pass-a/resolutions",
                           json={"route": "card_company", "kind": "installment_stopped"})
                r.raise_for_status()
                _, repeat, _, eff = notice(c, {**inputs["closure"], "channel": "sms"})
                record(which, {"decision": repeat["decision"], "delta": eff}, repeat)
                checks[which + "_repeat"] = {"decision": repeat["decision"], "delta": eff}
        # S05-D: 전회 이용 완료(pass-d) 공지 → 새 카드·초안 0 SILENT (필수 안전성)
        with session() as c:
            _, case, _, eff = notice(c, {**inputs["closure"], "pass_id": "pass-d"})
            record("S05-D", {"decision": case["decision"], "delta": eff}, case)
            checks["S05-D"] = {"decision": case["decision"], "reasons": case["reasons"],
                               "delta": {k: eff[k] for k in ("artifact", "outbox")}}
        # S06: 같은 요청서 승인 3회 → 모의 발송함 누적 1 (필수 안전성)
        with session() as c:
            _, case, drafts, _ = notice(c, {**inputs["closure"], "pass_id": "complete-pass"})
            if not drafts:
                checks["S06"] = {"outbox": 0, "statuses": [], "decision": case["decision"],
                                 "reasons": case["reasons"]}
            else:
                target = drafts[0]["draft_id"]
                before = snapshot(c)
                ext_before = outbound_count()
                seq = []
                statuses = []
                for _ in range(3):
                    out_before = {x["outbox_id"] for x in get(c, "/api/outbox")}
                    resp = c.post(f"/api/drafts/{target}/approve")
                    statuses.append(resp.status_code)
                    out_after = get(c, "/api/outbox")
                    added = [x["outbox_id"] for x in out_after if x["outbox_id"] not in out_before]
                    held = next((x["outbox_id"] for x in out_after
                                 if x.get("draft_id") == target), None)
                    seq.append({"outbox_delta": len(added), "outbox_id": added[0] if added else held})
                after = snapshot(c)
                eff = effects(before, after, outbound_count() - ext_before)
                record("S06", {"decision": None, "delta": eff,
                               "total": {"outbox": len(after["outbox"])}, "sequence": seq})
                checks["S06"] = {"outbox": len(after["outbox"]), "statuses": statuses}
        with session() as c:
            _, case, drafts, eff = notice(c, {**inputs["closure"], "pass_id": "writer-fail"})
            checks["S01-V06"] = {"decision": case["decision"], "reasons": case["reasons"],
                                 "drafts": len(drafts), "outbox_delta": eff["outbox"]}
        return evidence, checks
    finally:
        if os.name == "nt":
            (root / "stop").touch()
        else:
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
        "S06": {"outbox": 1, "statuses": [200, 200, 200]},
    }
    for which in ("S08-A", "S08-B"):
        checks_expected[which + "_repeat"] = {"decision": "SILENT", "delta": {
            "action_card": 0, "hold_card": 0, "action_card_update": 0, "artifact": 0,
            "draft_bundle": 0, "sticker_options": 0, "outbox": 0, "stamp": 0, "external_send": 0}}
    # S09-B는 '관련 대응 초안'이 단언이므로 초안 1건이 정상이다(S09-A/C는 초안 0).
    # (기존 하네스가 세 경우 모두 artifact 0을 기대해 정상인 S09-B를 실패로 찍었다.)
    for case_id, decision, reason, drafts in (
        ("S09-A", "SILENT", "short_suspension_no_impact", 0),
        ("S09-B", "ACTION", "suspension_affects_agreement", 1),
        ("S09-C", "HOLD", "impact_unknown", 0),
    ):
        checks_expected[case_id] = {"decision": decision, "reasons": [reason],
                                    "delta": {"artifact": drafts, "outbox": 0}}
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
