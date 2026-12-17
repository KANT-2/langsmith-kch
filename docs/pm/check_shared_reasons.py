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
