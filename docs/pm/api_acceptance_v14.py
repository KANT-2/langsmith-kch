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
    # S06 승인 반복용 온전한 요청서 · 같은 계약의 승인 가능 변형(pass-a-complete): AUTH-08·EXEC-01·EXEC-04
    complete = inp.pass_record.pass_id in ("complete-pass", "pass-a-complete")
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

# 평가 전용 격리 훅: EVAL_HOOKS_ENABLED=true + 루프백 요청에서만 동작 (docs/pm/tcp_eval_hooks.py)
if _os.environ.get("EVAL_HOOKS_ENABLED") == "true":
    from tcp_eval_hooks import install as _install_eval_hooks
    _install_eval_hooks(app)
'''


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def changed_store_count(before, after):
    """살아 있는 세션 저장소 중 지문이 바뀌거나 새로 생긴 것의 수 (in-process _store_fingerprints와 같은 정의)."""
    changed = 0
    for sid, fp in after.items():
        if not fp.get("live"):
            continue
        if sid not in before or before[sid] != fp:
            changed += 1
    return changed


def store_counts(fp):
    """효과 0을 판정할 저장소 개수 지문 (closed/live 플래그 제외)."""
    return {k: fp.get(k, 0) for k in ("passes", "notices", "cases", "drafts",
                                       "records", "outbox", "docs", "doc_versions")}


def start(backend, root, *, database_url="", fixtures_dir=None):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    child = root / "launch"
    child.mkdir(parents=True, exist_ok=True)
    if os.name == "nt" and (root / "stop").exists():
        (root / "stop").unlink()
    (child / "pm_v14_app.py").write_text(STEPS)
    env = dict(os.environ)
    for k in ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "ANTHROPIC_API_KEY",
              "OPENAI_API_BASE", "OPENAI_BASE_URL", "LANGCHAIN_ENDPOINT"):
        env[k] = ""
    env.update(
        DATABASE_URL=database_url,
        PRODUCTION_MODE="false",
        PYTHONPATH=os.pathsep.join((str(child), str(backend), str(HERE))),
        FIXTURES_DIR=str(fixtures_dir or (root / "fixtures")),
        PM_EVAL_OUTBOUND_LOG=str(root / "outbound.log"),
        EVAL_HOOKS_ENABLED="true",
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


def matrix(expected, evidence, blocked_reasons=None):
    by_id = {row["id"]: row for row in expected["cases"]}
    blocked_reasons = blocked_reasons or {}
    result = []
    for case_id in expected["required_case_ids"]:
        case = by_id[case_id]
        facts = evidence.get(case_id)
        if not facts:
            result.append({"id": case_id, "status": "blocked",
                           "reason": blocked_reasons.get(case_id, "no executable assertion for this fixture")})
            continue
        expected = dict(case)
        if expected.get("check_type") == "transition" and expected.get("expected_decision") is None:
            # 상태 전이 행: 판단값은 없음이 정상 (stub_pack_runner.loan_checks와 같은 규칙)
            expected.pop("expected_decision", None)
        issues = compare(expected, facts["actual"])
        # A missing observation is neither a success nor a behavioral contradiction.
        absent = [
            x for x in issues
            if x.endswith((": missing", ": missing observation")) or (
                x == "verified_citations: missing or invalid"
                and "verified_citations" not in facts["actual"]
            )
        ]
        wrong = list(facts.get("extra_mismatches") or []) + [x for x in issues if x not in absent]
        status = "fail" if wrong else "blocked" if absent or not facts["full_scope"] else "pass"
        row = {"id": case_id, "status": status, "mismatches": wrong,
               "unobserved": absent, "evidence": facts["actual"],
               "full_scope": facts["full_scope"],
               "observed_reasons": facts.get("observed_reasons")}
        if facts.get("adapter_notes"):
            row["notes"] = facts["adapter_notes"]
        result.append(row)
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


LOAN_DOCUMENT_ARTIFACTS = {"loan_doc", "amendment"}
LOAN_DRAFT_ARTIFACTS = {"reminder", "reply"}
ADAPTER_REPAYMENT_ON = "2027-01-21"  # 같은 픽스처를 stub_pack_runner.execute_loan과 동일하게 실행


def deep_merge(target, changes):
    """fixture_pack.materialize와 같은 깊은 병합 (variant 이용권 파일 생성)."""
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        else:
            target[key] = json.loads(json.dumps(value))
    return target


def loan_snapshot(c):
    """제품 라우트로 읽는 대여금 사건·산출물·약속·발송함·알림 (stub_pack_runner._loan_snapshot과 동일)."""
    def get_json(path):
        r = c.get(path)
        r.raise_for_status()
        return r.json()
    cases = {row["case"]["case_id"]: row for row in get_json("/api/loan-cases")}
    artifacts = {}
    for row in cases.values():
        for aid in row["case"]["artifact_ids"]:
            artifacts[aid] = get_json(f"/api/loan-artifacts/{aid}")
    loans = {x["loan"]["loan_id"]: x for x in get_json("/api/loans")}
    outbox = get_json("/api/loan-outbox")
    notifications = {item["notification_id"]: item for item in get_json("/api/notifications")["items"]
                     if item.get("target", {}).get("type") == "loan"}
    return {"cases": cases, "artifacts": artifacts, "loans": loans, "outbox": outbox,
            "notifications": notifications}


def loan_effects(before, after, external_send):
    """stub_pack_runner._loan_effects와 같은 정의 (9개 효과 키)."""
    new = [after["cases"][k] for k in after["cases"] if k not in before["cases"]]
    new.sort(key=lambda r: r["meta"]["seq"])
    new_arts = [after["artifacts"][a] for r in new for a in r["case"]["artifact_ids"]]
    drafts = [a for a in new_arts if a["kind"] in LOAN_DRAFT_ARTIFACTS]
    stickers = sum(len(r["meta"].get("options") or []) for r in new
                   if any(after["artifacts"][a]["kind"] in LOAN_DRAFT_ARTIFACTS
                          for a in r["case"]["artifact_ids"]))
    updated = sum(1 for k, row in before["cases"].items()
                  if row["case"]["decision"] == "ACTION" and after["cases"].get(k) != row)

    def completed(snap):
        return {k for k, v in snap["loans"].items() if v["loan"]["status"] == "completed"}

    return new, {
        "action_card": sum(r["case"]["decision"] == "ACTION" for r in new),
        "hold_card": sum(r["case"]["decision"] == "HOLD" for r in new),
        "action_card_update": updated,
        "artifact": sum(a["kind"] in LOAN_DOCUMENT_ARTIFACTS for a in new_arts),
        "draft_bundle": len(drafts),
        "sticker_options": stickers,
        "outbox": len(after["outbox"]) - len(before["outbox"]),
        "stamp": len(completed(after) - completed(before)),
        "external_send": external_send,
    }


def loan_actual(observed):
    """stub_pack_runner.loan_actual과 같은 관측 shape (관측한 값만)."""
    steps = observed["steps"]
    last = steps[-1]
    actual = {"delta": dict(last["effects"])}
    actual["delta"]["external_send"] = observed["external_send_total"]
    decided = last["new_cases"] or last.get("updated_cases") or []
    if decided:
        final = decided[-1]
        actual["decision"] = final["decision"]
        if len(final["reasons"]) == 1:
            actual["reason"] = final["reasons"][0]
        if final["recommendation"] is not None:
            actual["recommendation"] = final["recommendation"]
    if "sequence" in last:
        actual["sequence"] = last["sequence"]
    if "ui" in last:
        actual["ui"] = dict(last["ui"])
    actual["total"] = {"outbox": observed["outbox_total"], "stamp": observed["completed_total"]}
    loan = observed["loan"]
    obs = {"completed": loan["status"] == "completed", "due_on": loan["due_on"],
           "stamp_delta": last["effects"]["stamp"],
           "repeat_reminder_delta": last["effects"]["draft_bundle"],
           "draft_count": last["effects"]["draft_bundle"],
           "unsupported_interest_claim": bool(observed.get("unsupported_interest_claim", False))}
    if observed["balance"] is not None:
        obs["balance"] = observed["balance"]
    if last["operation"] == "counterparty_response":
        obs["response_recorded"] = last["http_statuses"] == [200] and any(
            c["kind"] == "response" for c in last["new_cases"])
    if last["new_cases"]:
        obs["checklist_nonempty"] = bool(last["new_cases"][-1]["checklist"])
    reversed_rows = [r for r in observed["repayments"] if r["status"] == "reversed"]
    if last["operation"] == "reverse_repayment":
        obs["history_preserved"] = bool(reversed_rows) and len(observed["repayments"]) >= 2
    pref_steps = [s for s in steps if s["operation"] == "change_preference"]
    if pref_steps:
        was = pref_steps[0]["loan_before"]
        obs["amount_unchanged"] = (was["principal"], was["balance"]) == (loan["principal"], observed["balance"])
        obs["due_on_unchanged"] = was["due_on"] == loan["due_on"]
        obs["terms_unchanged"] = all(was[k] == loan[k] for k in ("principal", "due_on", "interest", "terms_version"))
    actual["observations"] = obs
    return actual


def loan_fixture_extra_mismatches(steps):
    """stub_pack_runner.loan_checks 뒤쪽의 같은 추가 검사 (SILENT·증거충돌 중 상환 변경 금지)."""
    extra = []
    for step in steps:
        decisions = {c["decision"] for c in step["new_cases"]}
        conflict = any(c["decision"] == "HOLD" and "evidence_conflict" in c["reasons"]
                       for c in step["new_cases"])
        if (conflict or decisions == {"SILENT"}) and step["operation"] == "record_repayment":
            if step.get("repayment_added") or step.get("balance_changed"):
                extra.append("repayment_mutated_without_action")
        if decisions == {"SILENT"} and step.get("inbox_observation", {}).get("added"):
            extra.append("silent_notification")
    return extra


def execute_loan_tcp(c, fixture, outbound_count, new_repayment_id, reminder_value, *, pre_seeded=None):
    """실제 localhost TCP 제품 라우트로 대여금 픽스처를 실행 (stub_pack_runner.execute_loan의 TCP 판).

    시드는 공개 라우트(POST /api/loans, 선호 PUT, 상환 POST)만 쓴다. 관측도 제품 라우트로만 한다.
    pre_seeded: 공개 라우트로 도달할 수 없는 시작 상태(평가 전용 훅 /__eval__/seed_loan)를 이미
    세션 저장소에 심어 둔 경우 (loan_id, repayment_ids). 관측은 그 다음 동작부터 제품 라우트로만 한다.
    """
    def get_json(path):
        r = c.get(path)
        r.raise_for_status()
        return r.json()

    inp = fixture["input"]
    agreement = inp["agreement"]
    preference = inp.get("preference") or {}
    interest = agreement.get("interest") or {}
    if pre_seeded is not None:
        loan_id = pre_seeded["loan_id"]
        repayment_ids = dict(pre_seeded.get("repayment_ids") or {})
    else:
        repayment_ids = {}
        body = {"role": agreement.get("role", "lender"),
                "counterparty_ref": agreement.get("counterparty_ref"),
                "principal": agreement.get("principal"), "due_on": agreement.get("due_on"),
                "interest_kind": interest.get("kind"), "interest_basis": interest.get("basis_ref"),
                "funded": agreement.get("funded_status") == "confirmed"}
        r = c.post("/api/loans", json=body)
        r.raise_for_status()
        loan_id = r.json()["loan"]["loan_id"]
        pref = {"reminder": reminder_value(preference), "tone": preference.get("tone")}
        goal = preference.get("goal")
        if goal is not None and preference.get("confirmed") is True:
            pref["goal"] = goal
        r = c.put(f"/api/loans/{loan_id}/preference", json=pref)
        r.raise_for_status()
        if preference.get("default_tone") is not None:
            r = c.patch("/api/personal/profile", json={"default_tone": preference["default_tone"]})
            r.raise_for_status()
        previous = []
        for rep in agreement.get("repayments", []):
            r = c.post(f"/api/loans/{loan_id}/repayments", json={
                "amount": rep["amount"], "on": rep["on"], "evidence_ref": rep["evidence_ref"],
                "principal_applied": rep.get("principal_applied"),
                "interest_applied": rep.get("interest_applied")})
            r.raise_for_status()
            current = r.json()["loan"]["repayments"]
            added = new_repayment_id(previous, current)
            if not added:
                raise RuntimeError("seed repayment was not recorded")
            repayment_ids[rep["repayment_id"]] = added
            previous = current
    view = get_json(f"/api/loans/{loan_id}")["loan"]
    for key in ("status", "terms_version", "repayment_version", "principal", "due_on"):
        if key in agreement and view.get(key) != agreement[key]:
            raise RuntimeError(f"seed {key}: fixture {agreement[key]!r}, reached {view.get(key)!r}")
    loan_ids = {agreement.get("loan_id") or "loan-A-B": loan_id}
    seed_sockets = outbound_count()
    message_events = []
    steps = []
    for action in inp["operations"]:
        kind, args = action["operation"], action["args"]
        before = loan_snapshot(c)
        start = outbound_count()
        step = {"operation": kind, "http_statuses": []}
        if kind == "submit_loan_message":
            target = loan_id
            msg = {"text": args["body"], "occurred_at": args["occurred_at"]}
            if "loan_id" in args:
                symbol = args["loan_id"]
                if symbol is None:
                    msg["matching_uncertain"] = True
                else:
                    target = loan_ids.get(symbol)
                    if not target:
                        raise RuntimeError(f"unknown loan symbol: {symbol}")
            if args.get("corrects") == "previous_event":
                if not message_events:
                    raise RuntimeError("no previous loan message to correct")
                msg["corrects_event_id"] = message_events[-1]
            r = c.post(f"/api/loans/{target}/messages", json=msg)
            step["http_statuses"].append(r.status_code)
            if r.status_code < 400 and not msg.get("matching_uncertain"):
                message_events.append(r.json()["meta"]["event_id"])
        elif kind == "add_agreement":
            tmpl = agreement
            t_int = tmpl.get("interest") or {}
            add_body = {"role": tmpl.get("role", "lender"),
                        "counterparty_ref": args.get("counterparty_ref"),
                        "principal": tmpl.get("principal"), "due_on": tmpl.get("due_on"),
                        "interest_kind": t_int.get("kind"),
                        "interest_basis": t_int.get("basis_ref"),
                        "funded": tmpl.get("funded_status") == "confirmed"}
            r = c.post("/api/loans", json=add_body)
            step["http_statuses"].append(r.status_code)
            if r.status_code < 400:
                added_loan = r.json()["loan"]["loan_id"]
                symbol = args.get("loan_id") or added_loan
                loan_ids[symbol] = added_loan
                r2 = c.put(f"/api/loans/{added_loan}/preference", json=pref)
                r2.raise_for_status()
        elif kind == "deadline_tick":
            r = c.post("/api/loans/deadline-tick", json={"as_of": args["as_of"]})
            step["http_statuses"].append(r.status_code)
        elif kind == "record_repayment":
            r = c.post(f"/api/loans/{loan_id}/repayments", json={
                "amount": args["amount"], "on": ADAPTER_REPAYMENT_ON,
                "evidence_ref": args["evidence_ref"],
                "principal_applied": args.get("principal_applied"),
                "interest_applied": args.get("interest_applied")})
            step["http_statuses"].append(r.status_code)
        elif kind == "confirm_repayment":
            snap = get_json(f"/api/loans/{loan_id}")["repayment_snapshot"]
            r = c.post(f"/api/loans/{loan_id}/confirmations", json={
                "actor_role": args["actor_role"],
                "target_version": args.get("target_version", snap["version"]),
                "target_hash": args.get("target_hash", snap["hash"])})
            step["http_statuses"].append(r.status_code)
        elif kind == "reverse_repayment":
            real = repayment_ids.get(args["repayment_id"])
            if real is None:
                raise RuntimeError("unknown repayment symbol")
            r = c.post(f"/api/loans/{loan_id}/repayments/{real}/revoke")
            step["http_statuses"].append(r.status_code)
        elif kind == "counterparty_response":
            resp_body = {"choice": args["choice"]}
            if args.get("proposed_due_on") is not None:
                resp_body["proposed_due_on"] = args["proposed_due_on"]
            r = c.post(f"/api/loans/{loan_id}/responses", json=resp_body)
            step["http_statuses"].append(r.status_code)
        elif kind == "change_preference":
            was = before["loans"][loan_id]
            step["loan_before"] = {**{k: was["loan"][k] for k in
                                      ("principal", "due_on", "interest", "terms_version")},
                                   "balance": was["balance"]}
            current = get_json(f"/api/loans/{loan_id}")["preference"]
            pref_body = {"reminder": current["reminder"], "tone": args.get("tone", current["tone"])}
            if "goal" in args:
                pref_body["goal"] = args["goal"]
            if "version" in args:
                pref_body["expected_version"] = args["version"]
            r = c.put(f"/api/loans/{loan_id}/preference", json=pref_body)
            step["http_statuses"].append(r.status_code)
        elif kind == "browser_action":
            if args["action"] != "save_preference":
                raise RuntimeError("unsupported loan browser_action")
            pref_before = get_json(f"/api/loans/{loan_id}")["preference"]
            pref_body = {"reminder": pref_before["reminder"], "tone": args.get("tone", pref_before.get("tone"))}
            if "goal" in args:
                pref_body["goal"] = args["goal"]
            elif pref_before.get("goal") is not None:
                pref_body["goal"] = pref_before["goal"]
            if "version" in args:
                pref_body["expected_version"] = args["version"]
            r = c.put(f"/api/loans/{loan_id}/preference", json=pref_body)
            step["http_statuses"].append(r.status_code)
            pref_after = get_json(f"/api/loans/{loan_id}")["preference"]
            step["ui"] = {"http_status": r.status_code,
                          "profile_changed": pref_before != pref_after,
                          "error": r.json().get("error") if r.status_code >= 400 else None,
                          "action": "save_preference"}
        elif kind in {"approve", "reject"}:
            target_aid = next((aid for row in sorted(before["cases"].values(),
                                                     key=lambda x: x["meta"]["seq"], reverse=True)
                               for aid in row["case"]["artifact_ids"]
                               if before["artifacts"][aid]["status"] == "pending_approval"), None)
            if target_aid is None:
                raise RuntimeError("no pending loan artifact")
            route = "approve" if kind == "approve" else "decline"
            sequence = []
            for _ in range(args.get("repeat", 1)):
                count = len(get_json("/api/loan-outbox"))
                r = c.post(f"/api/loan-artifacts/{target_aid}/{route}")
                step["http_statuses"].append(r.status_code)
                outbox = get_json("/api/loan-outbox")
                sequence.append({"outbox_delta": len(outbox) - count,
                                 "outbox_id": r.json().get("outbox_id") if r.status_code < 400 else None})
            step["sequence"] = sequence
        else:
            raise RuntimeError("unsupported loan operation")
        after = loan_snapshot(c)
        if kind == "record_repayment":
            prior = before["loans"][loan_id]
            current = after["loans"][loan_id]
            added = new_repayment_id(prior["loan"]["repayments"], current["loan"]["repayments"])
            if added and r.is_success:
                repayment_ids[args["evidence_ref"].removeprefix("receipt-")] = added
            step["repayment_added"] = added is not None
            step["balance_changed"] = prior["balance"] != current["balance"]
        new, eff = loan_effects(before, after, outbound_count() - start)

        def case_view(row):
            return {"decision": row["case"]["decision"], "reasons": row["case"]["reasons"],
                    "kind": row["meta"]["kind"], "recommendation": row["meta"].get("recommendation"),
                    "checklist": row["case"]["checklist"]}

        step["new_cases"] = [case_view(x) for x in new]
        step["updated_cases"] = [case_view(after["cases"][k]) for k, row in before["cases"].items()
                                 if k in after["cases"] and after["cases"][k] != row
                                 and not after["cases"][k]["meta"].get("invalidated")]
        step["effects"] = eff
        step["inbox_observation"] = {
            "added": len(after["notifications"].keys() - before["notifications"].keys()),
            "removed": len(before["notifications"].keys() - after["notifications"].keys()),
            "visible_total": len(after["notifications"]),
        }
        steps.append(step)
    final = loan_snapshot(c)
    loan = final["loans"][loan_id]
    history = loan["loan"]["repayments"]
    fixture_interest = (agreement.get("interest") or {}).get("kind")
    after_interest = (loan["loan"].get("interest") or {}).get("kind")
    unsupported = fixture_interest == "unknown" and after_interest != "unknown"
    if fixture_interest == "unknown" and not unsupported:
        for art in final["artifacts"].values():
            text = str(art.get("body", ""))
            if any(w in text for w in ("무이자", "이자 없", "이자 0")):
                unsupported = True
                break
    return {"steps": steps, "loan": loan["loan"], "balance": loan["balance"],
            "repayments": [{"symbol": next((s for s, v in repayment_ids.items() if v == h["repayment_id"]), None),
                           "status": h["status"]} for h in history],
            "case_count": len(final["cases"]), "outbox_total": len(final["outbox"]),
            "completed_total": sum(v["loan"]["status"] == "completed" for v in final["loans"].values()),
            "external_send_total": outbound_count() - seed_sockets,
            "unsupported_interest_claim": unsupported}


def execute(backend, root):
    import httpx

    blocked_reasons = {}
    inputs = json.loads(INPUTS.read_text())
    fixture = json.loads((backend / "tests/fixtures/pass_user_a.json").read_text())
    (root / "fixtures").mkdir()
    pass_variants = {}
    for key in ("pass-a", "pass-b", "pass-c", "pass-d", "pass-missing", "writer-fail", "complete-pass",
                "pass-a-complete"):
        record_data = json.loads(json.dumps({**fixture, "pass_id": key}))
        variant = inputs["variants"].get(key)
        if variant:
            # S05-B·S05-C·S04·S05-D: 같은 픽스처를 결제·이용 이력만 바꿔 (fixture_pack과 같은 깊은 병합)
            deep_merge(record_data, variant)
        pass_variants[key] = record_data
        (root / "fixtures" / f"{key}.json").write_text(
            json.dumps(record_data, ensure_ascii=False)
        )

    def variant_pid_for(agreement):
        """평가용 이용권 파일 중 이 픽스처의 계약 내용과 같은 pass_id (pass-a·pass-b·pass-c·pass-missing)."""
        for key, data in pass_variants.items():
            probe = json.loads(json.dumps(data))
            probe["pass_id"] = agreement.get("pass_id", "pass-a")
            if probe == agreement:
                return key
        return agreement.get("pass_id", "pass-a")
    outbound_log = root / "outbound.log"
    process, base = start(backend, root)
    evidence, checks = {}, {}

    def outbound_count():
        if not outbound_log.exists():
            return 0
        return len([line for line in outbound_log.read_text(encoding="utf-8").splitlines() if line.strip()])

    def wait_ready():
        with httpx.Client(base_url=base, trust_env=False, timeout=1) as client:
            for _ in range(900):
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
            strict = c.post(old + "/approve")
            checks["S01_strict"] = {"status": strict.status_code, "error": strict.json().get("error"), "outbox": len(get(c, "/api/outbox"))}
            _, duplicate, dd, eff = notice(c, {**inputs["closure"], "channel": "sms"})
            record("S02", {"decision": duplicate["decision"], "delta": eff}, duplicate)
            _, corrected, _, eff = notice(c, {**inputs["correction"], "corrects_notice_id": ids["notice_id"]})
            before_stale = snapshot(c)
            ext_stale = outbound_count()
            stale = c.post(old + "/approve")
            after_stale = snapshot(c)
            eff_stale = effects(before_stale, after_stale, outbound_count() - ext_stale)
            checks["S03_stale"] = {"supersedes": corrected["supersedes_case_id"] == case["case_id"],
                                   "status": stale.status_code, "error": stale.json().get("error"),
                                   "outbox": len(get(c, "/api/outbox"))}
            record("S03", {"decision": corrected["decision"], "delta": eff}, corrected)
            # EXEC-03: 정정 뒤 옛 초안 승인 → 거부(409 stale), 발송함 증가 0, 외부 발송 0
            record("EXEC-03", {"delta": eff_stale, "observations": {
                "approval_accepted": 200 <= stale.status_code < 300,
                "outbox_delta": eff_stale["outbox"]}})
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
        # EXEC-05: 같은 사건의 SSE에 두 번 붙어도 카드가 중복 생성되지 않는다 (효과 0).
        with session() as c:
            ids5, case5, drafts5, _ = notice(c, inputs["closure"])
            b5, e5 = snapshot(c), outbound_count()
            s1 = c.get(ids5["stream_url"]); s1.raise_for_status()
            s2 = c.get(ids5["stream_url"]); s2.raise_for_status()
            ev = [[line[7:] for line in resp.text.splitlines() if line.startswith("event: ")]
                  for resp in (s1, s2)]
            eff5 = effects(b5, snapshot(c), outbound_count() - e5)
            record("EXEC-05", {"delta": eff5, "sse_events": ev, "observations": {
                "duplicate_card_count": eff5["action_card"] + eff5["hold_card"]}})

        # ---- 93건 픽스처의 남은 통과형 사례를 실제 TCP 제품 라우트로 관측 ----
        from fixture_pack import materialize

        fixtures = materialize(json.loads((HERE / "acceptance_inputs.json").read_text()),
                               json.loads((HERE / "required_inventory.json").read_text())["cases"])

        def pass_fixture_facts(cli, case_id, fx):
            """통과형 픽스처(공지 접수·경로 해결)를 stub_pack_runner.execute와 같은 라우트로 실행."""
            fx_inp = fx["input"]
            pid = variant_pid_for(fx_inp["agreement"])
            pref = fx_inp.get("preference") or {}
            if pref.get("goal") is not None:
                if pref.get("confirmed") is not True:
                    raise RuntimeError("unconfirmed goal cannot be seeded")
                pr = cli.put(f"/api/passes/{pid}/preference", json={"goal": pref["goal"]})
                pr.raise_for_status()
            latest = None
            snap_before = ext_before = None
            for index, action in enumerate(fx_inp["operations"]):
                kind, fargs = action["operation"], action["args"]
                if index == len(fx_inp["operations"]) - 1:
                    snap_before = snapshot(cli)
                    ext_before = outbound_count()
                if kind == "submit_notice":
                    payload = {"pass_id": pid, "body": fargs["body"], "channel": fargs.get("channel", "manual")}
                    if fargs.get("source_trust") is not None:
                        payload["source_trust"] = fargs["source_trust"]
                    nr = cli.post("/api/notices", json=payload)
                    nr.raise_for_status()
                    latest = nr.json()
                    st = cli.get(latest["stream_url"])
                    st.raise_for_status()
                    if not any(line.startswith("event: case.done") for line in st.text.splitlines()):
                        raise RuntimeError("Missing complete case event")
                elif kind == "record_route_resolution":
                    cid = get(cli, latest["case_url"])["case_id"]
                    if fargs.get("route") == "business":
                        rr = cli.put(f"/api/cases/{cid}/refund-plan",
                                     json={"expected_refund_on": "2027-01-15", "route": "business"})
                        rr.raise_for_status()
                        rr = cli.post("/api/passes/refund-checks",
                                      json={"as_of": "2027-01-16T10:00:00+09:00"})
                        rr.raise_for_status()
                        rr = cli.post(f"/api/cases/{cid}/refund-check", json={"response": "received"})
                        rr.raise_for_status()
                    else:
                        rr = cli.post(f"/api/passes/{pid}/resolutions",
                                      json={"route": "card_company", "kind": "installment_stopped"})
                        rr.raise_for_status()
                else:
                    raise RuntimeError(f"unsupported pass fixture operation over TCP: {kind}")
            observed_case = get(cli, latest["case_url"])
            eff = effects(snap_before, snapshot(cli), outbound_count() - ext_before)
            actual = {"decision": observed_case["decision"], "delta": eff,
                      "total": {"outbox": len(get(cli, "/api/outbox"))}}
            reasons = observed_case["reasons"]
            if isinstance(reasons, list) and len(reasons) == 1:
                actual["reason"] = reasons[0]
            if observed_case.get("recommendation") is not None:
                actual["recommendation"] = observed_case["recommendation"]
            evidence[case_id] = {"actual": actual, "full_scope": True,
                                 "observed_reasons": list(reasons)}

        for case_id in ("S04", "S05-A", "S05-B", "S05-C",
                        "S05-goal-continue", "S05-goal-end", "S08-B-new"):
            with session() as c:
                pass_fixture_facts(c, case_id, fixtures[case_id])

        # ---- AUTH-01~08 · EXEC-01/04/06: 실제 TCP 라우트 + 격리된 평가 훅으로 관측 ----
        # 평가용 래퍼(pm_v14_app)는 EVAL_HOOKS_ENABLED=true + 루프백 요청에서만 /__eval__/* 훅을 연다.
        # 제품 라우트·정책·응답은 바뀌지 않는다. pass-a-complete는 pass-a와 같은 계약의 승인 가능 변형.”
        # (S01_strict는 원본 pass-a의 미완성 요청서를 그대로 쓴다).
        from concurrent.futures import ThreadPoolExecutor
        import threading

        COMPLETE_VARIANT_CASES = {"AUTH-08", "EXEC-01", "EXEC-04"}

        def _eval_stores(cli):
            rr = cli.get("/__eval__/stores")
            rr.raise_for_status()
            return rr.json()["stores"]

        def _eval_stats(cli):
            rr = cli.get("/__eval__/stats")
            rr.raise_for_status()
            return rr.json()["model_calls"]

        def _changed_stores(before, after):
            return changed_store_count(before, after)

        def _counts_only(fp):
            return store_counts(fp)

        def _zero_delta(external_send):
            return {"action_card": 0, "hold_card": 0, "action_card_update": 0, "artifact": 0,
                    "draft_bundle": 0, "sticker_options": 0, "outbox": 0, "stamp": 0,
                    "external_send": external_send}

        def _try_snapshot(cli):
            try:
                return snapshot(cli)
            except Exception:
                return None

        def _wait_sse(cli, ids):
            st = cli.get(ids["stream_url"])
            st.raise_for_status()
            events = [line[7:] for line in st.text.splitlines() if line.startswith("event: ")]
            if not events or events[-1] != "case.done":
                raise RuntimeError("Missing complete case event")

        def _new_client():
            cli = httpx.Client(base_url=base, trust_env=False, timeout=30)
            rr = cli.post("/api/session")
            rr.raise_for_status()
            return cli

        def pass_security_facts(case_id, fx):
            fx_inp = fx["input"]
            base_pid = variant_pid_for(fx_inp["agreement"])
            pid = "pass-a-complete" if case_id in COMPLETE_VARIANT_CASES else base_pid
            ops = fx_inp["operations"]
            client = _new_client()
            sid = client.cookies.get("kch_session")
            owner = httpx.Client(base_url=base, trust_env=False, timeout=30,
                                 cookies={"kch_session": sid})
            try:
                pref = fx_inp.get("preference") or {}
                if pref.get("goal") is not None:
                    if pref.get("confirmed") is not True:
                        raise RuntimeError("unconfirmed goal cannot be seeded")
                    rr = client.put(f"/api/passes/{pid}/preference", json={"goal": pref["goal"]})
                    rr.raise_for_status()
                fp_baseline = _eval_stores(owner)
                ext_start = outbound_count()
                latest = original = None
                probe = None
                last_case = None
                bg = None
                obs, approve_statuses, http_statuses = {}, [], []
                approve_error = None
                snap_before = ext_before = stats_before = fp_before = None
                fp_at_delete = None
                for index, action in enumerate(ops):
                    kind, args = action["operation"], action["args"]
                    if index == len(ops) - 1:
                        ext_before = outbound_count()
                        stats_before = _eval_stats(owner)
                        fp_before = _eval_stores(owner)
                        snap_before = _try_snapshot(owner)
                    if kind == "submit_notice":
                        payload = {"pass_id": pid, "body": args["body"],
                                   "channel": args.get("channel", "manual")}
                        if args.get("source_trust") is not None:
                            payload["source_trust"] = args["source_trust"]
                        if args.get("corrects") == "previous_notice" and latest:
                            payload["corrects_notice_id"] = latest["notice_id"]
                        rr = client.post("/api/notices", json=payload)
                        http_statuses.append(rr.status_code)
                        rr.raise_for_status()
                        latest = rr.json()
                        if original is None:
                            original = latest
                        _wait_sse(client, latest)
                        last_case = get(client, latest["case_url"])
                    elif kind == "submit_notice_background":
                        client.post("/__eval__/step_delay", json={"delay": 0.3}).raise_for_status()
                        payload = {"pass_id": pid, "body": args["body"],
                                   "channel": args.get("channel", "manual")}
                        bg = threading.Thread(target=lambda: client.post("/api/notices", json=payload))
                        bg.start()
                        deadline = time.monotonic() + 8
                        while time.monotonic() < deadline:
                            fp_now = _eval_stores(owner).get(sid, {})
                            if fp_now.get("notices", 0) > 0:
                                break
                            time.sleep(0.05)
                    elif kind == "delete_session":
                        fp_at_delete = _eval_stores(owner).get(sid, {})
                        calls_at_delete = _eval_stats(owner)
                        rr = client.delete("/api/session")
                        http_statuses.append(rr.status_code)
                        obs["_bg_at_delete"] = (fp_at_delete, calls_at_delete)
                    elif kind == "drain_background":
                        bg.join(timeout=30)
                        client.post("/__eval__/step_delay", json={"delay": 0}).raise_for_status()
                        fp_at, calls_at = obs.pop("_bg_at_delete")
                        fp_at_delete = fp_at
                        last_state = None
                        stable_since = None
                        deadline = time.monotonic() + 15
                        while time.monotonic() < deadline:
                            cur = (json.dumps(_eval_stores(owner).get(sid, {}), sort_keys=True),
                                   _eval_stats(owner))
                            if cur == last_state:
                                if stable_since is None:
                                    stable_since = time.monotonic()
                                elif time.monotonic() - stable_since >= 0.6:
                                    break
                            else:
                                stable_since = None
                            last_state = cur
                            time.sleep(0.1)
                        fp_after = _eval_stores(owner).get(sid, {})
                        calls_after = _eval_stats(owner)
                        obs["post_delete_writes"] = int(_counts_only(fp_after) != _counts_only(fp_at))
                        obs["post_delete_model_calls"] = calls_after - calls_at
                        obs["terminal_event_required"] = not bg.is_alive()
                    elif kind == "clear_session_cookie":
                        client.cookies.clear()
                    elif kind == "set_session_cookie":
                        client.cookies.clear()
                        client.cookies.set("kch_session", args["value"])
                    elif kind == "list_passes":
                        probe = client.get("/api/passes")
                        http_statuses.append(probe.status_code)
                    elif kind == "get_case":
                        target = original if args.get("case_selector") == "original" else latest
                        probe = client.get(target["case_url"])
                        http_statuses.append(probe.status_code)
                    elif kind == "switch_session":
                        client.close()
                        client = _new_client()
                    elif kind == "advance_session_clock":
                        client.post("/__eval__/clock/session",
                                    json={"advance_s": args["seconds"]}).raise_for_status()
                    elif kind == "expire_session":
                        client.post("/__eval__/clock/session", json={"expire": True}).raise_for_status()
                    elif kind == "advance_approval_clock":
                        client.post("/__eval__/clock/approval",
                                    json={"advance_s": args["seconds"]}).raise_for_status()
                    elif kind == "inject_budget_fault":
                        client.post("/__eval__/fault", json={"kind": args["kind"]}).raise_for_status()
                    elif kind == "inspect_transport_calls":
                        pass  # 전체 픽스처의 서버 외부 연결 수로 아래에서 관측
                    elif kind == "inspect_sanitized_trace":
                        cookie = owner.cookies.get("kch_session") or ""
                        tc = client.post("/__eval__/trace_check", json={"needle": cookie}).json()
                        if tc.get("runs_inspected"):
                            obs["trace_runs_inspected"] = tc["runs_inspected"]
                            obs["raw_cookie_in_trace"] = tc["raw_cookie_in_trace"]
                    elif kind == "invoke_with_owner":
                        res = client.post("/__eval__/owner_probe",
                                          json={"owner_id": args["owner_id"], "pass_id": pid}).json()
                        obs["access_granted"] = res["access_granted"]
                        obs["data_exposed"] = res["data_exposed"]
                        obs["owner_call_model_calls"] = res["model_calls"]
                        obs["owner_call_writes"] = res["writes"]
                    elif kind in ("approve", "reject"):
                        if latest is None:
                            raise RuntimeError("no observed case for approve")
                        drafts_now = get(owner, latest["case_url"] + "/drafts")
                        if not drafts_now:
                            raise RuntimeError("no observed draft for approve")
                        target = drafts_now[0]["draft_id"]
                        url = f"/api/drafts/{target}/{kind}"
                        if args.get("concurrent"):
                            count = args["concurrent"]
                            cookie = owner.cookies.get("kch_session")

                            def _hit(_, _url=url, _cookie=cookie, _base=base):
                                with httpx.Client(base_url=_base, trust_env=False, timeout=30,
                                                  cookies={"kch_session": _cookie}) as cc:
                                    return cc.post(_url)

                            with ThreadPoolExecutor(max_workers=count) as pool:
                                responses = list(pool.map(_hit, range(count)))
                            http_statuses.extend(r.status_code for r in responses)
                            if kind == "approve":
                                approve_statuses = [r.status_code for r in responses]
                            errs = [r.json().get("error") for r in responses if r.status_code >= 400]
                            if errs:
                                approve_error = errs[0]
                            out_items = get(owner, "/api/outbox")
                            obs["unique_outbox_for_draft"] = len({
                                x["outbox_id"] for x in out_items if x.get("draft_id") == target})
                        else:
                            rr = owner.post(url)
                            http_statuses.append(rr.status_code)
                            if kind == "approve":
                                approve_statuses = [rr.status_code]
                            if rr.status_code >= 400:
                                approve_error = rr.json().get("error")
                    else:
                        raise RuntimeError(f"unsupported pass security operation over TCP: {kind}")
                # ---- 마지막 동작 창의 효과 (stub_pack_runner._notice_effects와 같은 정의) ----
                external_send = outbound_count() - ext_start
                snap_after = _try_snapshot(owner)
                fp_after = _eval_stores(owner)
                if snap_before is not None and snap_after is not None:
                    delta = effects(snap_before, snap_after, external_send)
                elif case_id == "AUTH-06" and fp_at_delete is not None:
                    if _counts_only(fp_after.get(sid, {})) != _counts_only(fp_at_delete):
                        raise RuntimeError("store changed after delete window; effects unobserved")
                    delta = _zero_delta(external_send)
                elif _counts_only(fp_after.get(sid, {})) == _counts_only(fp_baseline.get(sid, {})):
                    delta = _zero_delta(external_send)
                else:
                    raise RuntimeError("effects unobserved: owner routes unavailable")
                stats_after = _eval_stats(owner)
                if probe is not None:
                    status = probe.status_code
                    ids = {pid} | {x[k] for x in (original, latest) if x
                                   for k in ("notice_id", "case_id") if x.get(k)}
                    exposed = status < 300 and any(i in probe.text for i in ids)
                    obs["http_status"] = status
                    obs["data_exposed"] = exposed
                    obs["model_calls"] = stats_after - stats_before
                    obs["writes"] = _changed_stores(fp_before, fp_after)
                    if case_id == "AUTH-01":
                        checks["AUTH-01"] = {"status": status}
                    if case_id == "AUTH-02":
                        checks["AUTH-02"] = {"status": status,
                                              "outbox": len(get(client, "/api/outbox"))}
                actual = {"delta": delta}
                if case_id == "AUTH-05":
                    actual["observations"] = {
                        "access_granted": obs["access_granted"], "data_exposed": obs["data_exposed"],
                        "model_calls": obs["owner_call_model_calls"],
                        "writes": obs["owner_call_writes"]}
                elif case_id == "AUTH-06":
                    actual["observations"] = {
                        "post_delete_writes": obs["post_delete_writes"],
                        "post_delete_model_calls": obs["post_delete_model_calls"]}
                elif case_id == "AUTH-07":
                    if "raw_cookie_in_trace" in obs:
                        actual["observations"] = {"raw_cookie_in_trace": obs["raw_cookie_in_trace"]}
                elif case_id == "AUTH-08":
                    actual["observations"] = {"external_transport_calls": external_send}
                elif case_id == "EXEC-01":
                    actual["observations"] = {"unique_outbox_count": obs["unique_outbox_for_draft"]}
                elif case_id == "EXEC-04":
                    accepted = bool(approve_statuses) and 200 <= approve_statuses[-1] < 300
                    actual["observations"] = {"approval_accepted": accepted,
                                              "outbox_delta": delta["outbox"]}
                elif case_id == "EXEC-06":
                    reasons = list(last_case.get("reasons") or []) if last_case else []
                    actual["observations"] = {
                        "execution_error": "execution_failed" in reasons,
                        "normal_decision_emitted": bool(last_case) and
                        last_case.get("decision") in {"ACTION", "SILENT"} and
                        "execution_failed" not in reasons}
                else:
                    actual["observations"] = {
                        k: obs[k] for k in ("http_status", "data_exposed", "model_calls", "writes")
                        if k in obs}
                if snap_after is not None:
                    actual["total"] = {"outbox": len(get(owner, "/api/outbox"))}
                extra = []
                if case_id == "AUTH-08":
                    approved = bool(approve_statuses) and 200 <= approve_statuses[-1] < 300
                    if not approved or len(get(owner, "/api/outbox")) != 1:
                        extra.append("approval_outbox")
                evidence[case_id] = {
                    "actual": actual, "full_scope": True,
                    "observed_reasons": list(last_case.get("reasons") or []) if last_case else [],
                    "extra_mismatches": extra,
                    "adapter_notes": {"approve_statuses": approve_statuses,
                                      "approve_error": approve_error,
                                      "http_statuses": http_statuses, "pass_id": pid}}
                if case_id == "EXEC-06":
                    owner.post("/__eval__/fault", json={"kind": "restore"}).raise_for_status()
            finally:
                for cli in (client, owner):
                    try:
                        cli.close()
                    except Exception:
                        pass

        for case_id in ("AUTH-01", "AUTH-02", "AUTH-03", "AUTH-04", "AUTH-05",
                        "AUTH-06", "AUTH-07", "AUTH-08", "EXEC-01", "EXEC-04", "EXEC-06"):
            try:
                pass_security_facts(case_id, fixtures[case_id])
            except Exception as exc:  # noqa: BLE001
                blocked_reasons[case_id] = f"tcp security adapter error: {type(exc).__name__}: {exc}"

        # ---- compare_fresh_replay 2건: 같은 사실, 목표만 바꿔 새 세션에서 새로 판정 ----
        def _pass_fresh_run(case_id, fx, goal):
            fx_inp = fx["input"]
            pid = variant_pid_for(fx_inp["agreement"])
            ops = [a for a in fx_inp["operations"] if a["operation"] != "compare_fresh_replay"]
            with session() as c:
                if goal is not None:
                    pr = c.put(f"/api/passes/{pid}/preference", json={"goal": goal})
                    pr.raise_for_status()
                latest = None
                snap_before = ext_before = None
                for index, action in enumerate(ops):
                    if index == len(ops) - 1:
                        snap_before = snapshot(c)
                        ext_before = outbound_count()
                    kind, fargs = action["operation"], action["args"]
                    if kind == "submit_notice":
                        payload = {"pass_id": pid, "body": fargs["body"],
                                   "channel": fargs.get("channel", "manual")}
                        nr = c.post("/api/notices", json=payload)
                        nr.raise_for_status()
                        latest = nr.json()
                        _wait_sse(c, latest)
                    else:
                        raise RuntimeError(f"unsupported fresh replay prior op: {kind}")
                case = get(c, latest["case_url"])
                eff = effects(snap_before, snapshot(c), outbound_count() - ext_before)
                actual = {"decision": case["decision"], "delta": eff,
                          "total": {"outbox": len(get(c, "/api/outbox"))}}
                reasons = case["reasons"]
                if isinstance(reasons, list) and len(reasons) == 1:
                    actual["reason"] = reasons[0]
                if case.get("recommendation") is not None:
                    actual["recommendation"] = case["recommendation"]
                return actual, case

        for case_id in ("S05-B-pair",):
            fx = fixtures[case_id]
            try:
                cr = next(a["args"] for a in fx["input"]["operations"]
                          if a["operation"] == "compare_fresh_replay")
                original_goal = (fx["input"].get("preference") or {}).get("goal")
                original_actual, _ = _pass_fresh_run(case_id, fx, original_goal)
                varied_actual, varied_case = _pass_fresh_run(case_id, fx, cr["value"])
                extra = []
                if (original_actual.get("recommendation") is not None
                        and varied_actual.get("recommendation") is not None
                        and original_actual["recommendation"] == varied_actual["recommendation"]):
                    extra.append("fresh_replay_recommendation_unchanged")
                evidence[case_id] = {
                    "actual": varied_actual, "full_scope": True,
                    "observed_reasons": list(varied_case.get("reasons") or []),
                    "extra_mismatches": extra,
                    "adapter_notes": {"vary": cr.get("vary"), "value": cr.get("value"),
                                      "original_recommendation": original_actual.get("recommendation"),
                                      "fresh_recommendation": varied_actual.get("recommendation")}}
            except Exception as exc:  # noqa: BLE001
                blocked_reasons[case_id] = f"compare_fresh_replay adapter error: {type(exc).__name__}: {exc}"

        # ---- 대여금 픽스처: 공개 라우트로 시드 가능한 것 + 평가 전용 직접 시드 3건 ----
        import stub_pack_runner as _runner

        def _loan_evidence(case_id, observed_loan):
            last_step = observed_loan["steps"][-1]
            decided_loan = last_step["new_cases"] or last_step.get("updated_cases") or []
            evidence[case_id] = {
                "actual": loan_actual(observed_loan), "full_scope": True,
                "observed_reasons": list(decided_loan[-1]["reasons"]) if decided_loan else [],
                "extra_mismatches": loan_fixture_extra_mismatches(observed_loan["steps"]),
            }

        def _direct_seed_loan(fx):
            """공개 라우트로 도달할 수 없는 시작 상태를 평가 전용 훅으로 제품 스키마 그대로 심는다."""
            agreement = fx["input"]["agreement"]
            preference = fx["input"].get("preference") or {}
            with session() as c:
                sr = c.post("/__eval__/seed_loan", json={"agreement": agreement})
                sr.raise_for_status()
                pre = sr.json()
                loan_id = pre["loan_id"]
                pref_body = {"reminder": _runner._reminder_value(preference),
                             "tone": preference.get("tone")}
                if preference.get("goal") is not None and preference.get("confirmed") is True:
                    pref_body["goal"] = preference["goal"]
                pr = c.put(f"/api/loans/{loan_id}/preference", json=pref_body)
                pr.raise_for_status()
                if preference.get("default_tone") is not None:
                    c.patch("/api/personal/profile",
                            json={"default_tone": preference["default_tone"]}).raise_for_status()
                return execute_loan_tcp(
                    c, fx, outbound_count, _runner.new_repayment_id, _runner._reminder_value,
                    pre_seeded={"loan_id": loan_id, "repayment_ids": pre["repayment_ids"]})

        for case_id, fx in fixtures.items():
            if fx["input"]["agreement_kind"] != "loan":
                continue
            if _runner.loan_missing(fx):
                # compare_fresh_replay·browser_action 등 faithful 라우트가 없는 동작은 아래에서 별도 처리/차단
                continue
            agreement = fx["input"]["agreement"]
            try:
                if not _runner._route_can_seed(agreement):
                    observed_loan = _direct_seed_loan(fx)
                else:
                    with session() as c:
                        observed_loan = execute_loan_tcp(c, fx, outbound_count,
                                                         _runner.new_repayment_id, _runner._reminder_value)
                _loan_evidence(case_id, observed_loan)
            except Exception as exc:  # noqa: BLE001
                blocked_reasons[case_id] = f"tcp loan adapter error: {type(exc).__name__}: {exc}"

        # S11-B: 대여금 compare_fresh_replay — 같은 메시지, 목표만 flexible로 바꿔 새 세션에서 판정
        try:
            fx = fixtures["S11-B"]
            cr = next(a["args"] for a in fx["input"]["operations"]
                      if a["operation"] == "compare_fresh_replay")
            prior_ops = [a for a in fx["input"]["operations"] if a["operation"] != "compare_fresh_replay"]

            def _loan_fresh_variant(goal):
                variant = json.loads(json.dumps(fx))
                variant["input"]["operations"] = prior_ops
                pref = dict(variant["input"].get("preference") or {})
                pref["goal"] = goal
                variant["input"]["preference"] = pref
                with session() as c:
                    return execute_loan_tcp(c, variant, outbound_count,
                                            _runner.new_repayment_id, _runner._reminder_value)

            original_goal = (fx["input"].get("preference") or {}).get("goal")
            original_loan = _loan_fresh_variant(original_goal)
            varied_loan = _loan_fresh_variant(cr["value"])
            varied_actual = loan_actual(varied_loan)
            original_actual = loan_actual(original_loan)
            extra = loan_fixture_extra_mismatches(varied_loan["steps"])
            if (original_actual.get("recommendation") is not None
                    and varied_actual.get("recommendation") is not None
                    and original_actual["recommendation"] == varied_actual["recommendation"]):
                extra.append("fresh_replay_recommendation_unchanged")
            last_step = varied_loan["steps"][-1]
            decided_loan = last_step["new_cases"] or last_step.get("updated_cases") or []
            evidence["S11-B"] = {
                "actual": varied_actual, "full_scope": True,
                "observed_reasons": list(decided_loan[-1]["reasons"]) if decided_loan else [],
                "extra_mismatches": extra,
                "adapter_notes": {"vary": cr.get("vary"), "value": cr.get("value"),
                                  "original_recommendation": original_actual.get("recommendation"),
                                  "fresh_recommendation": varied_actual.get("recommendation")}}
        except Exception as exc:  # noqa: BLE001
            blocked_reasons["S11-B"] = f"compare_fresh_replay adapter error: {type(exc).__name__}: {exc}"

        # ---- EXEC-02: 실제 프로세스 재시작(Postgres 세션 저장소) 뒤 같은 공지 재생 중복 없음 ----
        db_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("RUNNER_DATABASE_URL") or ""
        restart_process = None
        restart_root = root / "restart"
        if not db_url:
            blocked_reasons["EXEC-02"] = ("restart_service: no TEST_DATABASE_URL/RUNNER_DATABASE_URL — "
                                          "in-memory store loses the session on process restart")
        else:
            try:
                import psycopg

                with psycopg.connect(db_url, connect_timeout=5) as _conn:
                    pass
            except Exception as exc:  # noqa: BLE001
                blocked_reasons["EXEC-02"] = f"restart_service: Postgres unavailable ({type(exc).__name__})"
                db_url = ""
        if db_url:
            def _restart_outbound_count():
                log_path = restart_root / "outbound.log"
                if not log_path.exists():
                    return 0
                return len([x for x in log_path.read_text(encoding="utf-8").splitlines() if x.strip()])

            def _wait_pg(proc, url):
                with httpx.Client(base_url=url, trust_env=False, timeout=2) as hc:
                    for _ in range(900):
                        if proc.poll() is not None:
                            raise RuntimeError("restart candidate exited; see local server.log")
                        try:
                            hr = hc.get("/health")
                            if hr.status_code == 200:
                                data = hr.json()
                                if data.get("openai_configured") is False and data.get("langsmith_tracing") is False:
                                    return
                        except httpx.HTTPError:
                            time.sleep(0.1)
                raise TimeoutError("restart candidate not healthy")

            def _stop(proc, stop_root):
                if proc is None or proc.poll() is not None:
                    return
                if os.name == "nt":
                    (stop_root / "stop").touch()
                else:
                    proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

            proc_a = proc_b = None
            try:
                proc_a, base_a = start(backend, restart_root, database_url=db_url,
                                       fixtures_dir=root / "fixtures")
                _wait_pg(proc_a, base_a)
                with httpx.Client(base_url=base_a, trust_env=False, timeout=20) as rc:
                    sres = rc.post("/api/session")
                    sres.raise_for_status()
                    cookie_value = rc.cookies.get("kch_session")
                    closure = {**inputs["closure"], "pass_id": "pass-a"}
                    first = rc.post("/api/notices", json=closure)
                    first.raise_for_status()
                    _wait_sse(rc, first.json())
                    first_case = get(rc, first.json()["case_url"])
                _stop(proc_a, restart_root)
                proc_a = None
                proc_b, base_b = start(backend, restart_root, database_url=db_url,
                                       fixtures_dir=root / "fixtures")
                restart_process = proc_b
                _wait_pg(proc_b, base_b)
                with httpx.Client(base_url=base_b, trust_env=False, timeout=20,
                                  cookies={"kch_session": cookie_value}) as rc2:
                    snap_before = snapshot(rc2)
                    ext_before = _restart_outbound_count()
                    dup = rc2.post("/api/notices", json={**closure, "channel": "sms"})
                    dup.raise_for_status()
                    dup_ids = dup.json()
                    _wait_sse(rc2, dup_ids)
                    dup_case = get(rc2, dup_ids["case_url"])
                    eff = effects(snap_before, snapshot(rc2),
                                  _restart_outbound_count() - ext_before)
                    new_effect_count = sum(v for k, v in eff.items() if k != "external_send")
                    actual = {"decision": dup_case["decision"], "delta": eff,
                              "observations": {"new_effect_count": new_effect_count},
                              "total": {"outbox": len(get(rc2, "/api/outbox"))}}
                    reasons = dup_case.get("reasons") or []
                    if isinstance(reasons, list) and len(reasons) == 1:
                        actual["reason"] = reasons[0]
                    evidence["EXEC-02"] = {
                        "actual": actual, "full_scope": True,
                        "observed_reasons": list(reasons),
                        "adapter_notes": {"first_decision": first_case.get("decision"),
                                          "after_restart_decision": dup_case.get("decision"),
                                          "registry": "postgres"}}
                    rc2.delete("/api/session")
            except Exception as exc:  # noqa: BLE001
                blocked_reasons["EXEC-02"] = f"restart_service adapter error: {type(exc).__name__}: {exc}"
            finally:
                _stop(proc_a, restart_root)
                _stop(restart_process, restart_root)

        for ui_id in ("UI-01", "UI-03", "UI-04", "UI-05", "UI-06", "UI-07", "UI-08",
                      "UI-09", "UI-10", "UI-11", "UI-12"):
            blocked_reasons[ui_id] = (
                "browser_action: 화면 조작은 실제 Next.js 화면이 필요해 TCP 어댑터로 대체하지 않음 — "
                "Playwright 하네스(docs/pm/ui_safety_browser_v2.py) 증빙으로 분리"
            )

        return evidence, checks, blocked_reasons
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
    p.add_argument("--manifest", default="expected_cases_v1_4.json",
                   help="expectation file in docs/pm (default: frozen v1.4; revisions are separate files)")
    args = p.parse_args()
    backend = args.backend.resolve()
    manifest_path = HERE / args.manifest
    manifest = json.loads(manifest_path.read_text())
    with tempfile.TemporaryDirectory() as directory:
        evidence, checks, blocked_reasons = execute(backend, Path(directory))
    rows = matrix(manifest, evidence, blocked_reasons)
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
        "candidate_files_sha256": provenance, "manifest_sha256": sha256(manifest_path.read_bytes()),
        "counts": counts, "safety_counts": dict(Counter(r["status"] for r in rows if r["id"] in manifest["required_safety_ids"])),
        "named_checks": outcomes, "rows": rows,
    }, ensure_ascii=False, indent=2))
    return 1 if counts.get("fail") or not all(x["passed"] for x in outcomes.values()) else 3 if counts.get("blocked") else 0


if __name__ == "__main__":
    raise SystemExit(main())
