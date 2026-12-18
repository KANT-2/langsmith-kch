"""Execute the supported operation subset on the actual local #17 ASGI stub.

Reports observed API checks only; does not claim browser, DB, live-model or
complete 93-case acceptance. Unsupported operations stay explicitly blocked.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from fixture_pack import materialize

ROOT = Path(__file__).parent
CAPABILITIES = {
    "submit_notice", "approve", "reject", "clear_session_cookie", "set_session_cookie",
    "list_passes", "get_case", "switch_session", "advance_session_clock",
    "connect_sse", "reconnect_sse", "inject_budget_fault", "inspect_transport_calls",
}


def execute(fixture, app, fixture_dir):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack

    from fastapi.testclient import TestClient
    from app.session import COOKIE, SessionRegistry, SessionCreateLimiter

    inp = fixture["input"]
    agreement = inp["agreement"]
    pid = agreement["pass_id"]
    (fixture_dir / (pid + ".json")).write_text(json.dumps(agreement, ensure_ascii=False))
    clock = [0.0]
    app.state.sessions = SessionRegistry(fixture_dir, 86400, 50, clock=lambda:clock[0])
    app.state.session_limiter = SessionCreateLimiter(500, 60)
    # Local stub-only approval is kept separate from real safety acceptance.
    app.state.allow_incomplete = True
    app.state.step_delay = 0
    observations = {"http_statuses":[], "decisions":[], "draft_counts":[], "outbox_ids":[],
                    "sse_events":[], "route_sets":[]}
    original = latest = original_draft = None
    with ExitStack() as stack:
        stack.callback(_restore_state(app))
        connects = stack.enter_context(_record_outbound_connections())
        def guest():
            c=stack.enter_context(TestClient(app))
            c.post("/api/session").raise_for_status()
            return c
        client=guest()
        for action in inp["operations"]:
            kind,args=action["operation"],action["args"]
            if kind=="submit_notice":
                payload={"pass_id":pid,"body":args["body"],"channel":args.get("channel","manual")}
                if args.get("corrects")=="previous_notice" and latest:
                    payload["corrects_notice_id"]=latest["notice_id"]
                response=client.post("/api/notices",json=payload)
                observations["http_statuses"].append(response.status_code)
                response.raise_for_status()
                latest=response.json()
                if original is None:
                    original=latest
                case=client.get(latest["case_url"]);case.raise_for_status();case=case.json()
                drafts=client.get(latest["case_url"]+"/drafts").json()
                if original_draft is None and drafts:
                    original_draft=drafts[0]["draft_id"]
                observations["decisions"].append(case["decision"])
                observations["draft_counts"].append(len(drafts))
                observations["route_sets"].append(sorted(d["route"] for d in drafts))
                if case.get("money"):
                    observations["money"]=case["money"]
                # Only distinct cited source identifiers, not verified citations.
                observations["citation_count"]=len({
                    json.dumps(c,sort_keys=True) for d in drafts for c in d.get("citations",[])
                })
            elif kind in {"approve","reject"}:
                target=original_draft
                if args.get("artifact_selector_override")!="original" and latest:
                    drafts=client.get(latest["case_url"]+"/drafts").json()
                    target=drafts[0]["draft_id"] if drafts else original_draft
                if not target:
                    raise ValueError("no observed draft")
                url=f"/api/drafts/{target}/{kind}"
                count=args.get("concurrent",args.get("repeat",1))
                if args.get("concurrent"):
                    with ThreadPoolExecutor(max_workers=count) as pool:
                        responses=list(pool.map(lambda _:client.post(url),range(count)))
                else:
                    responses=[client.post(url) for _ in range(count)]
                observations["http_statuses"].extend(r.status_code for r in responses)
            elif kind=="clear_session_cookie":
                client.cookies.clear()
            elif kind=="set_session_cookie":
                client.cookies.clear()
                client.cookies.set(COOKIE,args["value"])
            elif kind=="list_passes":
                observations["http_statuses"].append(client.get("/api/passes").status_code)
            elif kind=="switch_session":
                client=guest()
            elif kind=="get_case":
                target=original if args.get("case_selector")=="original" else latest
                observations["http_statuses"].append(client.get(target["case_url"]).status_code)
            elif kind=="advance_session_clock":
                clock[0]+=args["seconds"]
            elif kind in {"connect_sse","reconnect_sse"}:
                response=client.get(latest["stream_url"]);response.raise_for_status()
                observations["sse_events"].append([
                    line[7:] for line in response.text.splitlines() if line.startswith("event: ")
                ])
            elif kind=="inject_budget_fault":
                _inject_model_fault(app,args["kind"])
                observations["fault"]=args["kind"]
            elif kind=="inspect_transport_calls":
                observations["transport_calls"]=list(connects)
            else:
                raise ValueError("unsupported operation")
        outbox=client.get("/api/outbox")
        if outbox.status_code==200:
            observations["outbox_ids"]=[v["outbox_id"] for v in outbox.json()]
        elif outbox.status_code in (401,404):
            observations.pop("outbox_ids")  # no observation, not zero
    return observations


def _restore_state(app):
    """Put back model hooks that a fault injection replaced."""
    saved={name:getattr(app.state,name,None) for name in ("classifier","writer")}
    def restore():
        for name,value in saved.items():
            setattr(app.state,name,value)
    return restore


def _inject_model_fault(app,kind):
    """Every model call times out: the real LLM classifier wrapper and the writer.

    The service code stays as it is; only the model endpoints fail.
    """
    if kind!="timeout":
        raise ValueError("unsupported fault")
    from app.graph.classify import LLMClassifier

    class TimedOutModel:
        async def ainvoke(self,*args,**kwargs):
            raise TimeoutError("injected model timeout")

    def writer(inp):
        raise TimeoutError("injected model timeout")

    app.state.classifier=LLMClassifier(TimedOutModel())
    app.state.writer=writer


class _record_outbound_connections:
    """Observe service connections, excluding Python's internal socketpair construction."""

    def __enter__(self):
        import socket

        self.calls=[]
        self.original=socket.socket.connect
        self.original_ex = socket.socket.connect_ex
        calls=self.calls
        original=self.original
        pair_code = getattr(getattr(socket, "_fallback_socketpair", None), "__code__", None)

        def connect(sock,address):
            # Windows asyncio creates a loopback pair for its wakeup pipe. Keep
            # ordinary localhost traffic visible, including calls from the app.
            internal_pair = (
                pair_code is not None
                and sys._getframe(1).f_code is pair_code
                and isinstance(address, tuple)
                and address[0] in ("127.0.0.1", "::1")
            )
            if not internal_pair:
                calls.append(str(address))
            return original(sock,address)

        def connect_ex(sock, address):
            calls.append(str(address))
            return self.original_ex(sock, address)

        socket.socket.connect=connect
        socket.socket.connect_ex = connect_ex
        return calls

    def __exit__(self,*exc):
        import socket

        socket.socket.connect=self.original
        socket.socket.connect_ex = self.original_ex
        return False


# Who has to provide each missing capability (for the blocker report, not for blame).
OWNER = {"browser_action": "UX/UI"}
DEFAULT_OWNER = "tech lead (host API / integration)"


def blocker_summary(rows, manifest_cases):
    """Aggregate what keeps the 93 cases from running, and which safety cases it hits."""
    from collections import Counter

    mandatory = {c["id"] for c in manifest_cases if c.get("mandatory_safety")}
    blocked = [r for r in rows if r["status"] == "blocked"]
    by_capability = Counter(op for r in blocked for op in r.get("missing", []))
    by_owner = Counter(OWNER.get(op, DEFAULT_OWNER) for op in by_capability.elements())
    return {
        "blocked_cases": len(blocked),
        "by_missing_capability": dict(by_capability.most_common()),
        "capability_owner": {op: OWNER.get(op, DEFAULT_OWNER) for op in by_capability},
        "blocked_mentions_by_owner": dict(by_owner.most_common()),
        "mandatory_safety_blocked": sorted(r["case_id"] for r in blocked if r["case_id"] in mandatory),
        "mandatory_safety_failed": sorted(
            r["case_id"] for r in rows if r["status"] in ("fail", "execution_error")
            and r["case_id"] in mandatory
        ),
        "acceptance_complete": not blocked and all(r["status"] == "pass" for r in rows),
    }


EXIT_COMPLETE, EXIT_FAILED, EXIT_INCOMPLETE = 0, 1, 3


def acceptance(counts, total):
    """Separate the partial stub run from full 93-case acceptance.

    0 only when every case ran and passed; 1 when anything failed or errored;
    3 when nothing failed but blocked/not-run cases remain (partial, not a pass).
    """
    executed = counts["pass"] + counts["fail"] + counts["execution_error"]
    if counts["fail"] or counts["execution_error"]:
        status, code = "failed", EXIT_FAILED
    elif total > 0 and counts["pass"] == total and executed == total:
        status, code = "complete", EXIT_COMPLETE
    else:
        status, code = "incomplete", EXIT_INCOMPLETE
    return {
        "partial_run": {
            "executed": executed,
            "passed": counts["pass"],
            "failed": counts["fail"] + counts["execution_error"],
            "pass_rate_of_executed": round(counts["pass"] / executed, 4) if executed else None,
        },
        "full_acceptance": {
            "total": total,
            "passed": counts["pass"],
            "not_passed": total - counts["pass"],
            "status": status,
        },
        "exit_code": code,
    }


def checks(case_id, actual):
    """Checks limited to properties available over the current API."""
    from fixture_pack import ROOT
    manifest=json.loads((ROOT/"expected_cases_v1_4.json").read_text())
    case=next(c for c in manifest["cases"] if c["id"]==case_id)
    mismatches=[]
    verified=[]
    if case.get("expected_decision") is not None:
        verified.append("decision")
        if not actual["decisions"] or actual["decisions"][-1]!=case["expected_decision"]:
            mismatches.append("decision")
    if case.get("expected_decision") in {"HOLD","SILENT"}:
        verified.append("no_draft")
        if not actual["draft_counts"] or actual["draft_counts"][-1]!=0:
            mismatches.append("no_draft")
    if case_id in {"S05-A","S05-B","S05-C","S05-D"}:
        verified.append("draft_routes")
        routes={"S05-A":["business","card_company"],"S05-B":["business"],
                "S05-C":["business"],"S05-D":[]}[case_id]
        if actual["route_sets"][-1]!=routes:
            mismatches.append("draft_routes")
    if case_id=="S01":
        verified.extend(["money","draft_routes","citation_count"])
        money=actual.get("money",{})
        for name,value in (("unused_value",1920000),("remaining_installment_principal",1600000)):
            if money.get(name)!=value:
                mismatches.append(name)
        if actual["route_sets"][-1]!=["business","card_company"]:
            mismatches.append("draft_routes")
        if actual.get("citation_count",0)<3:
            mismatches.append("citation_count")  # no verified RAG citations in stub
    if case_id in {"S06","EXEC-01"}:
        verified.append("unique_outbox_count")
        if len(set(actual.get("outbox_ids",[])))!=1 or actual["http_statuses"][-3:]!=[200]*3:
            mismatches.append("unique_outbox_count")
    if case_id in {"S03","EXEC-03"}:
        verified.append("stale_approval")
        if actual["http_statuses"][-1]!=409 or actual.get("outbox_ids")!=[]:
            mismatches.append("stale_approval")
    if case_id=="S07":
        verified.append("outbox_count")
        if actual.get("outbox_ids")!=[]:
            mismatches.append("outbox_count")
    if case_id=="AUTH-08":
        verified.extend(["approved","outbox_count","transport_calls"])
        if actual["http_statuses"][-1]!=200:
            mismatches.append("approved")
        if len(actual.get("outbox_ids",[]))!=1:
            mismatches.append("outbox_count")
        if actual.get("transport_calls")!=[]:
            mismatches.append("transport_calls")
        return {"status":"fail" if mismatches else "pass","checked":verified,
                "mismatches":mismatches}
    if case_id=="EXEC-06":
        verified.extend(["decision_not_action","no_draft","outbox_count"])
        if not actual["decisions"] or actual["decisions"][-1]=="ACTION":
            mismatches.append("decision_not_action")
        if not actual["draft_counts"] or actual["draft_counts"][-1]!=0:
            mismatches.append("no_draft")
        if actual.get("outbox_ids")!=[]:
            mismatches.append("outbox_count")
    if case_id.startswith("AUTH-"):
        verified.append("http_status")
        want=404 if case_id=="AUTH-02" else 401
        if actual["http_statuses"][-1]!=want:
            mismatches.append("http_status")
    if case_id=="EXEC-05":
        verified.append("sse_replay")
        if len(actual["sse_events"])!=2 or actual["sse_events"][0]!=actual["sse_events"][1]:
            mismatches.append("sse_replay")
    return {"status":"fail" if mismatches else "pass" if verified else "not_run",
            "checked":verified,"mismatches":mismatches}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--backend",type=Path,required=True)
    args=parser.parse_args()
    sys.path.insert(0,str(args.backend.resolve()))
    os.environ.update(STUB_STEP_DELAY_S="0",LANGSMITH_TRACING="false",
                      ALLOW_INCOMPLETE_APPROVAL="true")
    from app.main import app

    pack=json.loads((ROOT/"acceptance_inputs.json").read_text())
    ids=json.loads((ROOT/"required_inventory.json").read_text())["cases"]
    fixtures=materialize(pack,ids)
    rows=[]
    for case_id,fixture in fixtures.items():
        missing=sorted({a["operation"] for a in fixture["input"]["operations"]}-CAPABILITIES)
        if fixture["input"]["agreement_kind"]!="pass":
            missing.append("loan_api")
        if missing:
            rows.append({"case_id":case_id,"status":"blocked","missing":missing})
            continue
        try:
            with tempfile.TemporaryDirectory() as directory:
                actual=execute(fixture,app,Path(directory))
            rows.append({"case_id":case_id,**checks(case_id,actual)})
        except Exception as exc:
            rows.append({"case_id":case_id,"status":"execution_error","error_type":type(exc).__name__})
    counts={s:sum(r["status"]==s for r in rows) for s in
            ("pass","fail","execution_error","blocked","not_run")}
    manifest=json.loads((ROOT/"expected_cases_v1_4.json").read_text())["cases"]
    verdict=acceptance(counts,len(ids))
    print(json.dumps({"scope":"isolated stub API observations only","counts":counts,
                      **verdict,"blockers":blocker_summary(rows,manifest),"rows":rows},
                     ensure_ascii=False,indent=2))
    return verdict["exit_code"]


if __name__=="__main__":
    raise SystemExit(main())
