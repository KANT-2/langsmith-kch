"""S13 completion decision, not storage or a stamp-writing service."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CompletionPlan:
    eligible: bool
    balance: int | None
    reason: str
    invalidate_completion: bool = False


def completion_plan(
    loan,
    confirmations,
    *,
    authorized_owner_id: str,
    target_hash: str,
    verified_interest_balance: int | None,
    previously_completed: bool = False,
):
    """Check current server-verified loan/confirmation snapshot without mutating it.

    Host must supply the hash of the current terms + repayment snapshot and
    authenticated confirmations, then recheck and commit atomically.
    """
    if not authorized_owner_id or loan.owner_id != authorized_owner_id:
        raise PermissionError("owner mismatch")
    if not target_hash:
        raise ValueError("current snapshot hash required")
    if loan.status not in {"active", "completed"} or loan.funded_status != "confirmed":
        return CompletionPlan(False, None, "missing_terms", previously_completed)
    if type(loan.principal) is not int or loan.principal <= 0 or loan.due_on is None:
        return CompletionPlan(False, None, "missing_terms", previously_completed)
    if loan.interest.kind not in {"none_explicit", "agreed"} or not loan.interest.basis_ref:
        return CompletionPlan(False, None, "interest_unknown", previously_completed)
    if loan.interest.kind == "agreed" and (
        type(verified_interest_balance) is not int or verified_interest_balance < 0
    ):
        return CompletionPlan(False, None, "interest_unknown", previously_completed)
    if (
        loan.interest.kind == "none_explicit"
        and verified_interest_balance is not None
        and (type(verified_interest_balance) is not int or verified_interest_balance != 0)
    ):
        return CompletionPlan(False, None, "evidence_conflict", previously_completed)
    paid, seen, sources = 0, set(), set()
    for row in loan.repayments:
        if row.repayment_id in seen:
            return CompletionPlan(False, None, "evidence_conflict", previously_completed)
        seen.add(row.repayment_id)
        if row.status == "pending":
            return CompletionPlan(False, None, "paid_claim_unverified", previously_completed)
        if row.status == "reversed":
            continue
        if row.status != "confirmed" or not row.evidence_ref or row.evidence_ref in sources:
            return CompletionPlan(False, None, "evidence_conflict", previously_completed)
        sources.add(row.evidence_ref)
        p, i = row.principal_applied, row.interest_applied
        if (
            type(p) is not int
            or type(i) is not int
            or min(p, i) < 0
            or type(row.amount) is not int
            or row.amount <= 0
            or p + i != row.amount
            or (loan.interest.kind == "none_explicit" and i != 0)
        ):
            return CompletionPlan(False, None, "evidence_conflict", previously_completed)
        paid += p
    if paid > loan.principal:
        return CompletionPlan(False, None, "evidence_conflict", previously_completed)
    balance = loan.principal - paid + (verified_interest_balance or 0)
    if balance:
        return CompletionPlan(
            False,
            balance,
            "evidence_conflict" if previously_completed else "partial_repayment",
            previously_completed,
        )
    latest = {}
    for row in confirmations:
        if (
            row.loan_id != loan.loan_id
            or row.target_kind != "repayment"
            or row.target_id != loan.loan_id
            or row.target_version != loan.repayment_version
            or row.target_hash != target_hash
            or row.actor_role not in {"owner", "counterparty"}
        ):
            continue
        previous = latest.get(row.actor_role)
        if previous is not None and row.confirmed_at == previous.confirmed_at:
            if row.choice != previous.choice:
                return CompletionPlan(False, 0, "evidence_conflict", previously_completed)
        if previous is None or row.confirmed_at > previous.confirmed_at:
            latest[row.actor_role] = row
    if set(latest) != {"owner", "counterparty"} or any(
        row.choice != "confirm" for row in latest.values()
    ):
        return CompletionPlan(False, 0, "waiting_other_confirmation", previously_completed)
    return CompletionPlan(True, 0, "fully_repaid")


def evaluate_repayment_snapshot(loan, confirmations, **context):
    """Translate verified completion evidence into the common Personal plan."""
    from .personal_policy import Plan, repayment_balance_plan

    result = completion_plan(loan, confirmations, **context)
    if result.eligible or result.reason in {"partial_repayment", "waiting_other_confirmation"}:
        return repayment_balance_plan(
            result.balance,
            eligible=result.eligible,
            previously_completed=context.get("previously_completed", False),
        )
    return Plan(
        "HOLD",
        result.reason,
        ("상환 증빙과 양측 확인 기록을 확인해 주세요.",),
        invalidate_previous=result.invalidate_completion,
    )
