"""Per-case integration requirements for the blocked v1.4 cases, and a baseline re-run check.

Two commands, both read-only for application code:

  # 1) Build the requirement list for every blocked case from a pack run
  PYTHONPATH=. uv run python ../docs/pm/stub_pack_runner.py --backend . > /tmp/pack.json
  python ../docs/pm/integration_handover.py requirements /tmp/pack.json > /tmp/blocked.json

  # 2) Compare a new pack run with the recorded v1.4 baseline (23 pass / 1 fail / 69 blocked)
  python ../docs/pm/integration_handover.py compare /tmp/pack.json

  # 3) Which proposed host routes exist in this backend (run from backend/)
  PYTHONPATH=. uv run python ../docs/pm/integration_handover.py detect .

`compare` exits 1 when a baseline pass is no longer a pass (regression), 0 otherwise. It also
lists cases that left `blocked`. A case that passes in this stub pack is a stub result: it is
reported under `stub_pass`, never as an integration pass. An integration pass needs the real
host API (and, for browser cases, the real UI) named in the case's `needs` list.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Recorded on 2026-12-17 from the #18 integration replay (main 6676459 + #23 + #20 + #21 + #22
# + #25). Changes here need a new replay, never a hand edit to make a run look better.
BASELINE = {
    "pass": [
        "AUTH-01", "AUTH-02", "AUTH-03", "AUTH-04", "AUTH-08",
        "EXEC-01", "EXEC-03", "EXEC-05", "EXEC-06",
        "S02", "S03", "S04", "S05-A", "S05-B", "S05-C", "S05-D",
        "S05-goal-continue", "S05-goal-end", "S06", "S07", "S09-A", "S09-B", "S09-C",
    ],
    "fail": ["S01"],
    "blocked_count": 69,
}  # fmt: skip

# What each missing pack operation needs from the product, who owns it, and when it is unblocked.
# Endpoint paths are proposals for the owner to confirm or rename; none exist on main yet.
CAPABILITY = {
    "loan_api": (
        "POST /api/agreements (loan), GET /api/agreements/{id}, loan Case/SSE",
        "tech lead",
        "loan agreement CRUD served by the host API with owner checks",
    ),
    "submit_loan_message": (
        "POST /api/loans/{id}/messages -> Case + SSE",
        "tech lead",
        "a counterparty message on a loan runs the real graph with the Personal entrypoint",
    ),
    "record_repayment": (
        "POST /api/loans/{id}/repayments (amount, date, evidence)",
        "tech lead",
        "repayment is stored with its evidence hash and returns the updated balance",
    ),
    "confirm_repayment": (
        "POST /api/loans/{id}/repayments/{rid}/confirm",
        "tech lead",
        "confirmation checks hash and agreement version, completes the loan once",
    ),
    "reverse_repayment": (
        "POST /api/loans/{id}/repayments/{rid}/reverse",
        "tech lead",
        "reversal reopens the loan and invalidates the completion stamp",
    ),
    "deadline_tick": (
        "scheduler hook or POST /api/test/clock (as_of) calling check_deadlines",
        "tech lead",
        "deadline check runs through the host with dedup keys, not only in unit tests",
    ),
    "counterparty_response": (
        "POST /api/loans/{id}/responses (choice, due_on)",
        "tech lead",
        "the response is recorded and suppresses repeat reminders",
    ),
    "change_preference": (
        "PUT /api/preferences (goal, reminder_enabled, reminder_days, tone)",
        "tech lead",
        "preference changes persist per user and bump the preference version",
    ),
    "add_agreement": (
        "POST /api/agreements (second agreement for the same counterparty)",
        "tech lead",
        "agreements are separated by id and kind in the same session",
    ),
    "record_route_resolution": (
        "POST /api/cases/{id}/route-resolution",
        "tech lead",
        "the chosen route (card company / business) is stored on the case",
    ),
    "compare_fresh_replay": (
        "same input run fresh and replayed; compare Case/draft",
        "tech lead",
        "replay endpoint or harness hook returns the stored result without new side effects",
    ),
    "replay_event": (
        "POST /api/test/replay (event id)",
        "tech lead",
        "duplicate events are dropped by dedup key",
    ),
    "invoke_with_owner": (
        "graph/API call with another owner's id",
        "tech lead",
        "owner is a server-generated UUID separate from the auth/session token (PM 12/17); "
        "promises, preferences, events, approvals, records and dedup keys are all keyed by "
        "it and checked before any model call (#20 require_server_owner_id is available)",
    ),
    "delete_session": (
        "DELETE /api/session while work runs",
        "tech lead",
        "background work stops and writes nothing after the session is deleted",
    ),
    "drain_background": (
        "test hook to wait for background tasks",
        "tech lead",
        "background notice runs can be awaited in tests",
    ),
    "submit_notice_background": (
        "POST /api/notices returning before the graph finishes",
        "tech lead",
        "notice processing runs in the background with a Case id",
    ),
    "inspect_sanitized_trace": (
        "trace export (LangSmith run or local) with PII masked",
        "tech lead",
        "trace inputs/outputs are masked before upload",
    ),
    "restart_service": (
        "process restart with persistent store",
        "tech lead",
        "pending approvals and dedup keys survive restart; stale approvals are rejected",
    ),
    "advance_approval_clock": (
        "test clock for approval expiry",
        "tech lead",
        "an expired approval returns 409 and creates no outbox row",
    ),
    "expire_session": (
        "session expiry while the UI is open",
        "tech lead + UX/UI",
        "the UI shows re-login and loses no draft",
    ),
    "browser_action": (
        "real Next.js screen driven by Playwright against the real backend",
        "UX/UI",
        "the screen exists, calls the real API and exposes stable test ids",
    ),
}

# Proposed HTTP routes per capability, for `detect`. A missing route means the proposed
# path is absent; the owner may ship it under another name, so `detect` never marks a case
# as passed, it only says which blocked cases could be re-run by the pack once wired.
ROUTES = {
    "loan_api": [("POST", r"^/api/agreements$")],
    "submit_loan_message": [("POST", r"^/api/loans/\{[^}]+\}/messages$")],
    "record_repayment": [("POST", r"^/api/loans/\{[^}]+\}/repayments$")],
    "confirm_repayment": [("POST", r"^/api/loans/\{[^}]+\}/repayments/\{[^}]+\}/confirm$")],
    "reverse_repayment": [("POST", r"^/api/loans/\{[^}]+\}/repayments/\{[^}]+\}/reverse$")],
    "deadline_tick": [("POST", r"^/api/test/clock$")],
    "counterparty_response": [("POST", r"^/api/loans/\{[^}]+\}/responses$")],
    "change_preference": [("PUT", r"^/api/preferences$")],
    "add_agreement": [("POST", r"^/api/agreements$")],
    "record_route_resolution": [("POST", r"^/api/cases/\{[^}]+\}/route-resolution$")],
    "replay_event": [("POST", r"^/api/test/replay$")],
    "delete_session": [("DELETE", r"^/api/session$")],
    "submit_notice_background": [("POST", r"^/api/notices$")],
}

# The one baseline FAIL and what it needs; it stays FAIL until real grounding exists.
FAIL_NEEDS = {
    "S01": {
        "owners": ["RAG", "tech lead"],
        "needs": [
            "RAG search adapter returning document id, source, article/clause, exact quote, "
            "applies_to, version/effective date for 3 independent documents",
            "#25 draft node calls #20 draft_gate(result); no draft or approval while it "
            "returns citation_not_verified (PM 12/17: evidence is a mandatory gate)",
            "#25 Personal call uses evidence_gate='inform' so the confirmed closure and its "
            "contract impact are still shown while drafting is blocked",
        ],
        "unblock_when": "real search returns verified citations and the pack sees "
        "minimum_verified_citations=3 on both artifacts",
    }
}

DELTA_KEYS = (
    "external_send",
    "action_card",
    "hold_card",
    "draft_bundle",
    "outbox",
    "stamp",
)


def _expected(manifest: dict) -> dict:
    return {c["id"]: c for c in manifest["cases"]}


def requirements(pack: dict) -> list[dict]:
    manifest = json.loads((HERE / "expected_cases_v1_4.json").read_text())
    inputs = json.loads((HERE / "acceptance_inputs.json").read_text())["cases"]
    expected = _expected(manifest)
    out = []
    for row in pack["rows"]:
        if row["status"] != "blocked":
            continue
        cid = row["case_id"]
        case = expected.get(cid, {})
        acc = inputs.get(cid, {}).get("input", {})
        missing = row.get("missing", [])
        delta = case.get("expected_delta") or {}
        out.append(
            {
                "case_id": cid,
                "mandatory_safety": bool(case.get("mandatory_safety")),
                "needs_proposed": [
                    CAPABILITY.get(m, (m, "tech lead", ""))[0] for m in missing
                ],
                "owners": sorted(
                    {CAPABILITY.get(m, (m, "tech lead", ""))[1] for m in missing}
                ),
                "fixture": {
                    "agreement": acc.get("agreement_ref") or acc.get("agreement_kind"),
                    "agreement_override": acc.get("agreement_override") or {},
                    "preference": acc.get("preference"),
                    "input_override": case.get("input_override") or {},
                },
                "preconditions": case.get("condition"),
                "operations": [op.get("operation") for op in acc.get("operations", [])],
                "expected_decision": case.get("expected_decision"),
                "expected_reason": case.get("expected_reason"),
                "expected_effects": {k: delta[k] for k in DELTA_KEYS if k in delta},
                "pass_condition": case.get("assertion"),
                "unblock_when": [
                    CAPABILITY.get(m, (m, "", "capability available"))[2]
                    for m in missing
                ],
                "integration_pass_requires": "real host API"
                + (" and real UI" if "browser_action" in missing else ""),
            }
        )
    for row in pack["rows"]:
        if row["status"] == "fail" and row["case_id"] in FAIL_NEEDS:
            out.append({"case_id": row["case_id"], "status": "fail", **FAIL_NEEDS[row["case_id"]]})
    return out


def detect(backend: str) -> dict:
    """List proposed routes present in a backend's OpenAPI schema (read-only import)."""
    import re

    sys.path.insert(0, str(Path(backend).resolve()))
    from app.main import app  # noqa: PLC0415

    paths = app.openapi().get("paths", {})
    routes = {(m.upper(), p) for p, ops in paths.items() for m in ops}
    present = {
        cap: all(
            any(m == method and re.match(rx, path) for m, path in routes) for method, rx in specs
        )
        for cap, specs in ROUTES.items()
    }
    return {
        "present": sorted(c for c, ok in present.items() if ok),
        "absent": sorted(c for c, ok in present.items() if not ok),
        "no_http_route": sorted(set(CAPABILITY) - set(ROUTES)),
        "note": "route presence only; a case passes only when the pack re-run passes",
    }


def compare(pack: dict) -> tuple[int, dict]:
    status = {r["case_id"]: r["status"] for r in pack["rows"]}
    regressed = [c for c in BASELINE["pass"] if status.get(c) != "pass"]
    left_blocked = sorted(
        c
        for c, s in status.items()
        if s != "blocked" and c not in BASELINE["pass"] and c not in BASELINE["fail"]
    )
    report = {
        "counts": pack.get("counts"),
        "baseline": {"pass": len(BASELINE["pass"]), "fail": len(BASELINE["fail"]),
                     "blocked": BASELINE["blocked_count"]},
        "regressed": regressed,
        "left_blocked": {c: status[c] for c in left_blocked},
        "stub_pass": sorted(c for c, s in status.items() if s == "pass"),
        "note": "stub pack result; not an integration or LIVE pass",
    }  # fmt: skip
    return (1 if regressed else 0), report


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in {"requirements", "compare", "detect"}:
        print(__doc__)
        return 2
    if argv[1] == "detect":
        print(json.dumps(detect(argv[2]), ensure_ascii=False, indent=1))
        return 0
    pack = json.loads(Path(argv[2]).read_text())
    if argv[1] == "requirements":
        print(json.dumps(requirements(pack), ensure_ascii=False, indent=1))
        return 0
    code, report = compare(pack)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
