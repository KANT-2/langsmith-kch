"""Independent precheck contract; shared schema integration runs in #18."""

from enum import StrEnum

import pytest

from app.agents.personal_policy import precheck
from app.agents.personal_reason import ReasonContractPending, resolve_case_reason

CASES = [
    ({"agreement_id": None}, "HOLD", "agreement_unconfirmed"),
    ({"matching_uncertain": True}, "HOLD", "agreement_unconfirmed"),
    ({"exact_duplicate": True}, "SILENT", "duplicate_event"),
    ({"semantic_duplicate": True}, "SILENT", "semantic_duplicate"),
    ({"order_uncertain": True}, "HOLD", "event_order_uncertain"),
    ({"older_than_latest": True}, "SILENT", "newer_event_exists"),
    ({"correction_verified": True, "evidence_revoked": True}, "HOLD", "evidence_conflict"),
    ({"correction_verified": True, "missing_evidence": True}, "HOLD", "evidence_conflict"),
    ({"correction_verified": True, "evidence_conflict": True}, "HOLD", "evidence_conflict"),
    ({"correction_verified": True}, "ACTION", "correction_received"),
    ({"related": False}, "SILENT", "unrelated_event"),
    ({"all_routes_resolved": True}, "SILENT", "all_routes_resolved"),
    ({"no_new_facts": True, "previously_handled": True}, "SILENT", "no_new_facts"),
    ({"impact_unknown": True}, "HOLD", "impact_unknown"),
    ({"missing_evidence": True}, "HOLD", "evidence_conflict"),
]


@pytest.mark.parametrize(
    "kind", ["notice", "deadline", "loan_message", "loan_response", "repayment"]
)
@pytest.mark.parametrize(("flags", "decision", "reason"), CASES)
def test_precheck_return_paths(kind, flags, decision, reason):
    facts = dict(owner_id="a", authorized_owner_id="a", agreement_id="p", kind=kind)
    plan = precheck({**facts, **flags})
    if reason == "all_routes_resolved" and kind != "notice":
        assert plan is None
    else:
        assert (plan.decision, plan.reason) == (decision, reason)


class NoticeReason(StrEnum):
    DUPLICATE = "duplicate_notice"
    NEWER = "newer_notice_exists"
    SEMANTIC = "semantic_duplicate"
    CONFLICT = "evidence_conflict"


class LoanReason(StrEnum):
    DUPLICATE = "duplicate_event"
    NEWER = "newer_event_exists"
    SEMANTIC = "semantic_duplicate"
    CONFLICT = "evidence_conflict"


@pytest.mark.parametrize(
    ("reason", "notice"),
    [
        ("duplicate_event", "duplicate_notice"),
        ("newer_event_exists", "newer_notice_exists"),
        ("semantic_duplicate", "semantic_duplicate"),
        ("evidence_conflict", "evidence_conflict"),
    ],
)
def test_case_reason_mapping(reason, notice):
    assert resolve_case_reason(reason, NoticeReason, kind="notice").value == notice
    assert resolve_case_reason(reason, LoanReason, kind="loan").value == reason


@pytest.mark.parametrize(("kind", "enum"), [("notice", NoticeReason), ("loan", LoanReason)])
def test_unknown_reason_fails_closed(kind, enum):
    with pytest.raises(ReasonContractPending):
        resolve_case_reason("unregistered_reason", enum, kind=kind)


@pytest.mark.parametrize("kind", ["deadline", "loan_message", "loan_response", "repayment"])
def test_notice_route_flag_cannot_hide_missing_loan_evidence(kind):
    facts = dict(owner_id="a", authorized_owner_id="a", agreement_id="p", kind=kind)
    plan = precheck(dict(facts, all_routes_resolved=True, missing_evidence=True))
    assert (plan.decision, plan.reason) == ("HOLD", "evidence_conflict")
