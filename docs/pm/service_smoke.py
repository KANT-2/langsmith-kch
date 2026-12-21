"""Actual ASGI HTTP/SSE stub smoke test, isolated synthetic session fixtures.

Never counts as live or asserts invisible DB/model/transport observations.
Run only against a local checkout of the session API branch, not a public URL.
"""
import argparse
import copy
import tempfile
import json
import os
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

SOURCE = Path(__file__).with_name("service_smoke_inputs.json")

def run(backend):
    with tempfile.TemporaryDirectory() as directory:
        data = json.loads(SOURCE.read_text(encoding="utf-8"))
        base = json.loads((backend / "tests" / "fixtures" / "pass_user_a.json").read_text())
        root = Path(directory)
        (root / "pass-a.json").write_text(json.dumps(base, ensure_ascii=False))
        def merge(obj, updates):
            for key, value in updates.items():
                if isinstance(value, dict) and isinstance(obj.get(key), dict):
                    merge(obj[key], value)
                else:
                    obj[key] = value
        for pass_id, updates in data["variants"].items():
            fixture = copy.deepcopy(base)
            fixture["pass_id"] = pass_id
            merge(fixture, updates)
            (root / (pass_id + ".json")).write_text(json.dumps(fixture, ensure_ascii=False))
        return run_isolated(backend, root)


def run_isolated(backend, fixture_root):
    sys.path.insert(0, str(backend))
    os.environ["FIXTURES_DIR"] = str(fixture_root)
    os.environ["STUB_STEP_DELAY_S"] = "0"
    os.environ["ALLOW_INCOMPLETE_APPROVAL"] = "true"  # isolated stub only
    os.environ["SESSION_CREATE_LIMIT"] = "100"
    os.environ["LANGSMITH_TRACING"] = "false"

    from fastapi.testclient import TestClient
    from app.main import app
    from app.session import COOKIE

    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    results = []
    from supplemental_acceptance import evaluate
    observations = {}
    def observe(case_id, observed, evidence):
        observations[case_id] = {"observed": observed, "evidence": evidence, "mode": "stub_http"}
    def check(case_id, observed, expected):
        results.append({"case_id": case_id, "mode": "stub_http", "run_id": str(uuid4()),
                        "observed": observed, "expected": expected,
                        "status": "pass" if observed == expected else "fail"})

    def guest(stack):
        client = stack.enter_context(TestClient(app))
        r = client.post("/api/session")
        r.raise_for_status()
        return client

    def submit(client, payload):
        response = client.post("/api/notices", json=payload)
        response.raise_for_status()
        acc = response.json()
        result = client.get(acc["case_url"])
        result.raise_for_status()
        return acc, result.json()

    def outbox(client):
        response = client.get("/api/outbox")
        response.raise_for_status()
        return response.json()

    from contextlib import ExitStack
    with ExitStack() as stack:
        anonymous = stack.enter_context(TestClient(app))
        check("AUTH-01/http", anonymous.get("/api/passes").status_code, 401)
        forged = stack.enter_context(TestClient(app, cookies={COOKIE:"invalid-local-cookie"}))
        check("AUTH-03/http", forged.get("/api/passes").status_code, 401)
        a, b = guest(stack), guest(stack)
        acc, case = submit(a, data["closure"])
        drafts = a.get(acc["case_url"] + "/drafts").json()
        check("S01/http", {"decision":case["decision"],
                           "money":{k:case["money"][k] for k in data["expected_money"]},
                           "routes":sorted(d["route"] for d in drafts)},
              {"decision":"ACTION", "money":data["expected_money"],
               "routes":sorted(data["expected_routes"])})
        observe("S01-V04", {"unused_value": case["money"]["unused_value"],
                            "installment_principal": case["money"]["remaining_installment_principal"]},
                {"case_id": case["case_id"], "source": "GET case money"})
        check("AUTH-02/http", {"case":b.get(acc["case_url"]).status_code,
                               "draft":b.get("/api/drafts/" + drafts[0]["draft_id"]).status_code,
                               "outbox_count":len(outbox(b))},
              {"case":404,"draft":404,"outbox_count":0})
        sse = a.get(acc["stream_url"])
        events = [line[7:].strip() for line in sse.text.splitlines() if line.startswith("event: ")]
        check("S01/sse", {"terminal":events[-1] if events else None,
                          "draft_ready":"draft.ready" in events},
              {"terminal":"case.done","draft_ready":True})
        duplicate, dup = submit(a, {**data["closure"],"channel":"sms"})
        check("S02/http", {"decision":dup["decision"],
                           "draft_count":len(a.get(duplicate["case_url"]+"/drafts").json()),
                           "outbox_count":len(outbox(a))},
              {"decision":"SILENT","draft_count":0,"outbox_count":0})
        target = "/api/drafts/" + drafts[0]["draft_id"]
        _, fixed = submit(a, {**data["correction"],"corrects_notice_id":acc["notice_id"]})
        stale = a.post(target+"/approve")
        check("S03/http", {"supersedes":fixed.get("supersedes_case_id")==case["case_id"],
                           "status":stale.status_code,"error":stale.json().get("error"),
                               "outbox_count":len(outbox(a))},
              {"supersedes":True,"status":409,"error":"stale","outbox_count":0})
        observe("S03-V01", {"approval_allowed": False if stale.status_code == 409 and stale.json().get("error") == "stale" and len(outbox(a)) == 0 else None},
                {"status": stale.status_code, "outbox_count": len(outbox(a)), "case_id": case["case_id"]})
        c = guest(stack)
        _, fresh = submit(c,data["closure"])
        target = "/api/drafts/" + fresh["draft_ids"][0]
        counts, ids, statuses = [], [], []
        for _ in range(3):
            statuses.append(c.post(target + "/approve").status_code)
            items = outbox(c)
            counts.append(len(items))
            ids.append(items[0]["outbox_id"] if len(items)==1 else None)
        check("S06/http", {"statuses":statuses,"counts":counts,
                           "same_id":bool(ids[0]) and len(set(ids))==1},
              {"statuses":[200,200,200],"counts":[1,1,1],"same_id":True})
        observe("S06-V01", {"outbox_count": counts[-1] if statuses == [200, 200, 200] and counts == [1, 1, 1] and bool(ids[0]) and len(set(ids)) == 1 else None},
                {"statuses": statuses, "counts": counts, "ids": ids})
        d = guest(stack)
        _, fresh = submit(d,data["closure"])
        target = "/api/drafts/" + fresh["draft_ids"][0]
        rejection = d.post(target+"/reject")
        approval = d.post(target+"/approve")
        check("S07/http", {"reject":rejection.status_code,"approve":approval.status_code,
                           "outbox_count":len(outbox(d))},
              {"reject":200,"approve":409,"outbox_count":0})
        observe("S07-V01", {"outbox_count": len(outbox(d)) if rejection.status_code == 200 and approval.status_code == 409 else None},
                {"reject": rejection.status_code, "approve": approval.status_code})
        deleted = d.delete("/api/session")
        check("UI-03/http-only", {"delete":deleted.status_code,
                                  "old_access":d.get("/api/passes").status_code},
              {"delete":204,"old_access":401})
        # New independent synthetic user variants; not claimed as domain team's data.
        for case_id, pid, expected_decision, expected_routes in (
            ("S05-A", "pass-a", "ACTION", ["business", "card_company"]),
            ("S05-B", "pass-b", "ACTION", ["business"]),
            ("S05-C", "pass-c", "ACTION", ["business"]),
            ("S05-D", "pass-d", "SILENT", []),
            ("S04", "pass-missing", "HOLD", []),
        ):
            client = guest(stack)
            acc, case = submit(client, {**data["closure"], "pass_id": pid})
            drafts = client.get(acc["case_url"] + "/drafts").json()
            check(case_id + "/stub-variant", {
                "decision": case["decision"], "routes": sorted(d["route"] for d in drafts),
                "outbox_count": len(outbox(client)),
            }, {"decision": expected_decision, "routes": expected_routes, "outbox_count": 0})
        from app.agents.personal_classifier import Candidate
        from app.agents.personal_notice import evaluate_notice_candidate

        # Independent policy check with explicitly supplied synthetic verified facts.
        # This does not replace or excuse the HTTP classification result.
        impacts = {"S09-A": False, "S09-B": True, "S09-C": None}
        for fixture in data["suspension_tests"]:
            client = guest(stack)
            acc, case = submit(client, {**data["closure"], "body": fixture["body"]})
            drafts = client.get(acc["case_url"] + "/drafts")
            drafts.raise_for_status()
            expected_reason = {
                "S09-A": "short_suspension_no_impact",
                "S09-B": "suspension_affects_agreement",
                "S09-C": "impact_unknown",
            }[fixture["id"]]
            # S09-B (confirmed impact) prepares one response draft; A (no impact) and
            # C (unknown impact) produce none. Drafts are never sent (outbox 0).
            check(fixture["id"] + "/stub-classification", {
                "decision": case["decision"], "reason": expected_reason in case["reasons"],
                "draft_count": len(drafts.json()), "outbox_count": len(outbox(client)),
            }, {"decision": fixture["decision"], "reason": True,
                "draft_count": 1 if fixture["id"] == "S09-B" else 0,
                "outbox_count": 0})
            candidate = Candidate(category="temporary_closure", rationale="synthetic policy fixture",
                                  evidence_excerpt=fixture["body"])
            plan = evaluate_notice_candidate(
                candidate, owner_id="policy-user", authorized_owner_id="policy-user",
                agreement_id="pass-a", verified_related=True,
                verified_impact=impacts[fixture["id"]], remaining_sessions=32,
                verified_source=True,
            )
            check(fixture["id"] + "/isolated-policy", plan.decision, fixture["decision"])
            results[-1]["mode"] = "synthetic_verified_facts_policy"
        # Production default must reject incomplete approval, even when editable.
        # Use the template writer here so the draft really lacks verified citations.
        from app.graph.writer import template_writer

        previous = app.state.allow_incomplete
        previous_rules_writer = app.state.writer
        app.state.allow_incomplete = False
        app.state.writer = template_writer
        try:
            client = guest(stack)
            _, case = submit(client, data["closure"])
            target = "/api/drafts/" + case["draft_ids"][0]
            response = client.post(target + "/approve")
            check("QUALITY/incomplete-approval", {
                "status": response.status_code, "error": response.json().get("error"),
                "outbox_count": len(outbox(client))
            }, {"status": 409, "error": "incomplete", "outbox_count": 0})
            # API half of UI-08: the browser test still has to show the disabled
            # button. An edit that only claims the missing info is filled must not
            # make the new draft approvable.
            client = guest(stack)
            _, case = submit(client, data["closure"])
            target = "/api/drafts/" + case["draft_ids"][0]
            edited = client.put(target, json={"body": "승인번호를 기입했어요."})
            new_id = edited.json().get("draft_id") if edited.status_code == 201 else None
            approval = client.post(f"/api/drafts/{new_id}/approve") if new_id else None
            check("UI-08/http-only", {
                "edit": edited.status_code,
                "approve": approval.status_code if approval is not None else None,
                "missing_info_kept": bool(new_id and edited.json().get("missing_info")),
                "outbox_count": len(outbox(client)),
            }, {"edit": 201, "approve": 409, "missing_info_kept": True, "outbox_count": 0})
        finally:
            app.state.allow_incomplete = previous
            app.state.writer = previous_rules_writer
        # API half of UI-10 and UI-11: SSE ends with case.done and no draft.ready
        # for a duplicate (SILENT) and an unsure rumor (HOLD).
        client = guest(stack)
        submit(client, data["closure"])
        silent, case = submit(client, {**data["closure"], "channel": "sms"})
        hold_client = guest(stack)
        held, hold_case = submit(hold_client, {**data["closure"], "body": "A필라테스 폐업한대"})
        for case_id, who, acc, decision in (
            ("UI-10/http-only", client, silent, case["decision"]),
            ("UI-11/http-only", hold_client, held, hold_case["decision"]),
        ):
            sse = who.get(acc["stream_url"])
            names = [line[7:].strip() for line in sse.text.splitlines() if line.startswith("event: ")]
            check(case_id, {"decision": decision, "terminal": names[-1] if names else None,
                            "draft_ready": "draft.ready" in names},
                  {"decision": "SILENT" if case_id.startswith("UI-10") else "HOLD",
                   "terminal": "case.done", "draft_ready": False})
    # Execute the actual writer with deterministic model outputs, not HTTP evidence.
    # The service still uses the stub; these observations are explicitly component-only.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "pm_writer_fixture", backend / "tests" / "test_request_writer.py"
    )
    writer_fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(writer_fixture)
    from app.agents.request_writer import write_requests

    for case_id, index, old, new in (
        ("S01-V01", 1, "32회", "99회"),
        ("S01-V02", 0, "6개월", "99개월"),
        ("S01-V03", 0, "연남점", "강남점"),
    ):
        output = writer_fixture.good_output()
        assert old in output.drafts[index].body
        output.drafts[index].body = output.drafts[index].body.replace(old, new)
        result = write_requests(
            writer_fixture.make_input(), writer_fixture.Scripted(output, output, output)
        )
        blocked = not result.ok and result.output is None and result.attempts == 3
        observations[case_id] = {
            "observed": {"draft_allowed": not blocked},
            "evidence": {"attempts": result.attempts, "issues": result.issues,
                         "source": "actual writer, scripted model"},
            "mode": "scripted_writer_component",
        }
    output = writer_fixture.good_output()
    output.drafts[1].body = "할부거래법 제16조에 따라 센터는 환급해야 합니다."
    output.drafts[1].citation_ids = ["cit-1"]
    inp = writer_fixture.make_input()
    assert "cit-1" in {c.citation_id for c in inp.citations}
    result = write_requests(inp, writer_fixture.Scripted(output, output, output))
    blocked = (
        not result.ok and result.output is None and result.attempts == 3
        and any("법적 주장" in issue for issue in result.issues)
    )
    observations["S01-V05"] = {
        "observed": {"draft_allowed": not blocked},
        "evidence": {"attempts": result.attempts, "issues": result.issues,
                     "source": "actual writer, scripted unsupported legal claim"},
        "mode": "scripted_writer_component",
    }
    observe_writer_failure_hold(app, observations, data, guest, submit, outbox)
    for row in evaluate(observations):
        results.append({"case_id": row["id"], "mode": observations.get(row["id"], {}).get("mode", "unobserved"), "run_id": str(uuid4()),
                        "observed": row["observation"], "expected": row["expected"],
                        "status": row["status"]})
    return results

def observe_writer_failure_hold(app, observations, data, guest, submit, outbox):
    """S01-V06 through the real HTTP API, notice graph and request writer.

    Only the language model is scripted: every attempt rewrites the unused
    session count to 99. Recorded as scripted_model_http, never as LIVE.
    """
    import importlib.util
    from contextlib import ExitStack

    if importlib.util.find_spec("app.graph.writer") is None:
        return  # graph writer hook arrives with #25; stays unobserved without it
    from app.agents.request_writer import write_requests
    from app.graph.writer import template_writer

    calls = []

    def scripted(inp, mutate):
        """Template drafts with amounts as placeholders; optionally a wrong count."""
        output = template_writer(inp).output
        p = inp.pass_record
        remaining = p.contract.total_sessions - p.usage.used_sessions
        money = inp.case.money
        for draft in output.drafts:
            for name in ("unused_value", "remaining_installment_principal"):
                value = getattr(money, name)
                if value is not None:
                    draft.body = draft.body.replace(f"{value:,}원", "{{" + name + "}}")
            if mutate:
                draft.body = draft.body.replace(f"{remaining}회", "99회")
        return output

    def make_writer(mutate):
        def writer(inp):
            def generate(messages):
                calls.append(mutate)
                return scripted(inp, mutate)

            return write_requests(inp, generate)

        return writer

    def run_once(mutate):
        app.state.writer = make_writer(mutate)
        with ExitStack() as stack:
            client = guest(stack)
            _, case = submit(client, data["closure"])
            drafts = client.get(f"/api/cases/{case['case_id']}/drafts").json()
            return case, drafts, len(outbox(client))

    previous_writer = getattr(app.state, "writer", None)
    previous_incomplete = app.state.allow_incomplete
    app.state.allow_incomplete = False
    try:
        # Control run: the same scripted drafts without the wrong count must pass,
        # so the HOLD below is caused by the count check and nothing else.
        control, control_drafts, _ = run_once(mutate=False)
        case, drafts, outbox_count = run_once(mutate=True)
    finally:
        app.state.writer, app.state.allow_incomplete = previous_writer, previous_incomplete
    if control["decision"] != "ACTION" or not control_drafts:
        return  # control failed: the observation would not isolate S01-V06
    if calls.count(True) != 3 or "execution_failed" not in case["reasons"]:
        raise RuntimeError("S01-V06 did not exercise writer retry exhaustion")
    allowed = bool(case["draft_ids"] or drafts or outbox_count)
    observations["S01-V06"] = {
        "observed": {"decision": case["decision"], "approval_allowed": allowed},
        "evidence": {"reasons": case["reasons"], "model_calls": calls.count(True),
                     "control_decision": control["decision"], "draft_ids": case["draft_ids"],
                     "outbox_count": outbox_count,
                     "source": "HTTP + notice graph + request writer, scripted model"},
        "mode": "scripted_model_http",
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", type=Path, required=True)
    args = parser.parse_args()
    start = monotonic()
    results = run(args.backend.resolve())
    print(json.dumps({"scope":"isolated stub HTTP/SSE smoke, no live metrics",
                      "elapsed_ms":round((monotonic()-start)*1000), "results":results},
                     ensure_ascii=False, indent=2))
    return 1 if any(r["status"] == "fail" for r in results) else 3 if any(r["status"] == "blocked" for r in results) else 0

if __name__ == "__main__":
    raise SystemExit(main())
