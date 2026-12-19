"""Run S13 guard against actual #16 Pydantic schemas when available."""

from datetime import UTC, datetime
from importlib import import_module

from app.agents.personal_completion import completion_plan


def run():
    schemas = import_module("app.schemas")
    agreement = schemas.LoanAgreement.model_validate(
        {
            "loan_id": "loan",
            "owner_id": "a",
            "role": "lender",
            "counterparty_ref": "b",
            "principal": 1000000,
            "due_on": "2027-01-25",
            "interest": {"kind": "none_explicit", "basis_ref": "signed"},
            "funded_status": "confirmed",
            "terms_version": 1,
            "repayment_version": 2,
            "status": "active",
            "repayments": [
                {
                    "repayment_id": "r1",
                    "amount": 300000,
                    "on": "2027-01-10",
                    "principal_applied": 300000,
                    "interest_applied": 0,
                    "evidence_ref": "receipt1",
                    "status": "confirmed",
                },
                {
                    "repayment_id": "r2",
                    "amount": 700000,
                    "on": "2027-01-25",
                    "principal_applied": 700000,
                    "interest_applied": 0,
                    "evidence_ref": "receipt2",
                    "status": "confirmed",
                },
            ],
        }
    )

    def confirm(role, version=2, hash_value="current"):
        return schemas.LoanConfirmation(
            confirmation_id=role,
            loan_id="loan",
            target_kind="repayment",
            target_id="loan",
            target_version=version,
            target_hash=hash_value,
            actor_role=role,
            choice="confirm",
            confirmed_at=datetime.now(UTC),
        )

    def check(loan, confirms, **kwargs):
        return completion_plan(
            loan,
            confirms,
            authorized_owner_id="a",
            target_hash="current",
            verified_interest_balance=0,
            **kwargs,
        )

    owner, other = confirm("owner"), confirm("counterparty")
    cases = [
        ("S13-A", check(agreement, [owner, other]).eligible is True),
        ("S13-B1", not check(agreement, [owner]).eligible),
        ("S13-version", not check(agreement, [owner, confirm("counterparty", version=1)]).eligible),
        (
            "S13-hash",
            not check(agreement, [owner, confirm("counterparty", hash_value="old")]).eligible,
        ),
    ]
    reversed_loan = agreement.model_copy(deep=True)
    reversed_loan.repayments[1].status = "reversed"
    reversed_loan.repayment_version = 3
    cases.append(
        (
            "S13-B3",
            check(reversed_loan, [owner, other], previously_completed=True).invalidate_completion,
        )
    )
    partial = agreement.model_copy(deep=True)
    partial.repayments[1].amount = 400000
    partial.repayments[1].principal_applied = 400000
    cases.append(("S13-B2", check(partial, []).balance == 300000))
    for scenario, passed in cases:
        assert passed, scenario
        print(scenario, "PASS")
    print(f"{len(cases)}/{len(cases)} shared-schema completion guard checks")


if __name__ == "__main__":
    run()
