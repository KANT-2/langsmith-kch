from app.agents.personal_reason import ReasonContractPending, resolve_shared_reason
from app.schemas.common import ReasonCode
from app.schemas.loan import LoanReasonCode

COMMON = {
    "no_new_facts", "unrelated_event", "agreement_unconfirmed",
    "event_order_uncertain", "execution_failed", "impact_unknown",
}
NOTICE = {"all_routes_resolved", "no_impact", "suspension_affects_agreement", "succession_notice"}
LOAN = {"deadline_passed", "inactive_agreement", "payment_check_required"}

for enum, allowed, forbidden in (
    (ReasonCode, COMMON | NOTICE, LOAN),
    (LoanReasonCode, COMMON | LOAN, NOTICE),
):
    for reason in sorted(allowed):
        assert resolve_shared_reason(reason, enum).value == reason
    for reason in sorted(forbidden | {"notice_action_required", "unknown_reason"}):
        try:
            resolve_shared_reason(reason, enum)
        except ReasonContractPending:
            pass
        else:
            raise AssertionError(f"Unexpected accepted reason: {reason}")
print("Shared reason contract: 19 accepted and 11 rejected checks passed")


# Exercise the actual shared Case boundary, not a substitute enum.
from datetime import datetime, timezone
from app.agents.personal_policy import precheck
from app.schemas.case import Case
from app.schemas.loan import LoanCase
from app.schemas.personal import AgreementKind
from app.schemas.reasons import case_reason

paths = [
    ({"agreement_id": None}, "agreement_unconfirmed"),
    ({"matching_uncertain": True}, "agreement_unconfirmed"),
    ({"exact_duplicate": True}, "duplicate_event"),
    ({"semantic_duplicate": True}, "semantic_duplicate"),
    ({"order_uncertain": True}, "event_order_uncertain"),
    ({"older_than_latest": True}, "newer_event_exists"),
    ({"correction_verified": True, "evidence_revoked": True}, "evidence_conflict"),
    ({"correction_verified": True, "missing_evidence": True}, "evidence_conflict"),
    ({"correction_verified": True, "evidence_conflict": True}, "evidence_conflict"),
    ({"correction_verified": True}, "correction_received"),
    ({"related": False}, "unrelated_event"),
    ({"no_new_facts": True, "previously_handled": True}, "no_new_facts"),
    ({"impact_unknown": True}, "impact_unknown"),
    ({"missing_evidence": True}, "evidence_conflict"),
]
aliases = {"duplicate_event": "duplicate_notice", "newer_event_exists": "newer_notice_exists"}
count = 0
for kind in ("notice", "deadline", "loan_message", "loan_response", "repayment"):
    notice = kind == "notice"
    domain = AgreementKind.PASS if notice else AgreementKind.LOAN
    for flags, expected in paths + ([({"all_routes_resolved": True}, "all_routes_resolved")] if notice else []):
        facts = dict(owner_id="a", authorized_owner_id="a", agreement_id="p", kind=kind)
        plan = precheck({**facts, **flags})
        assert plan.reason == expected
        reason = case_reason(domain, plan.reason)
        value = aliases.get(expected, expected) if notice else expected
        assert reason.value == value
        common = dict(case_id="c", decision=plan.decision, reasons=[reason],
                      summary="contract check", checklist=list(plan.checklist),
                      created_at=datetime.now(timezone.utc))
        model = Case if notice else LoanCase
        obj = model(**common, **({"pass_id": "p", "notice_id": "e"} if notice
                                 else {"loan_id": "p", "event_id": "e"}))
        payload = obj.model_dump(mode="json")
        assert payload["reasons"] == [value] and payload["decision"] == plan.decision
        assert model.model_validate_json(obj.model_dump_json()) == obj
        count += 1
    for invalid in ("unknown_reason", "notice_action_required"):
        try:
            case_reason(domain, invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Unexpected accepted reason: {invalid}")
print(f"Actual shared Case contract: {count} round trips and 10 unknown-reason rejections")

for kind in ("deadline", "loan_message", "loan_response", "repayment"):
    facts = dict(owner_id="a", authorized_owner_id="a", agreement_id="p", kind=kind,
                 all_routes_resolved=True)
    assert precheck(facts) is None
    assert precheck(dict(facts, missing_evidence=True)).reason == "evidence_conflict"
    try:
        case_reason(AgreementKind.LOAN, "all_routes_resolved")
    except ValueError:
        pass
    else:
        raise AssertionError("Notice-only reason accepted for loan")
print("Notice-only route contract: 12 checks passed")
