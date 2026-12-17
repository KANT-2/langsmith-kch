"""Per-case integration requirements for the blocked v1.4 cases, and a baseline re-run check.

Two commands, both read-only for application code:

  # 1) Build the requirement list for every blocked case from a pack run
  PYTHONPATH=. uv run python ../docs/pm/stub_pack_runner.py --backend . > /tmp/pack.json
  python ../docs/pm/integration_handover.py requirements /tmp/pack.json > /tmp/blocked.json

  # 2) Compare a new pack run with the recorded v1.4 baseline (23 pass / 1 fail / 69 blocked)
  python ../docs/pm/integration_handover.py compare /tmp/pack.json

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
        "every read/write checks owner_id before any model call",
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
    return out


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
    if len(argv) != 3 or argv[1] not in {"requirements", "compare"}:
        print(__doc__)
        return 2
    pack = json.loads(Path(argv[2]).read_text())
    if argv[1] == "requirements":
        print(json.dumps(requirements(pack), ensure_ascii=False, indent=1))
        return 0
    code, report = compare(pack)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
