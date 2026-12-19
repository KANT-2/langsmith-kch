"""Run on a checkout containing #19 schemas and deadline producer + PM adapter."""

from datetime import date, datetime
from importlib import import_module
from itertools import count

from app.agents.personal_graph import evaluate_deadline_graph
from app.schemas import AgreementRef, LoanAgreement, PersonalProfile, Preference


def run():
    # Optional #19 producer is only present in an integration checkout.
    check_deadlines = import_module("app.events.deadline").check_deadlines
    due = date(2027, 1, 25)
    confirmed = datetime.fromisoformat("2027-01-01T09:00:00+09:00")
    ref = AgreementRef(kind="loan", ref_id="loan", owner_id="owner")
    loan = LoanAgreement(
        loan_id="loan",
        owner_id="owner",
        role="lender",
        counterparty_ref="B",
        principal=1000000,
        due_on=due,
        interest={"kind": "none_explicit", "basis_ref": "signed"},
        terms_version=1,
        status="active",
        funded_status="confirmed",
    )
    cases = [
        ("D3", True, 3, "2027-01-22T09:00:00+09:00", False, "ACTION"),
        ("D0-D3", True, 3, "2027-01-25T09:00:00+09:00", False, "SILENT"),
        ("D0-off", False, None, "2027-01-25T09:00:00+09:00", False, "SILENT"),
        ("D0-check", False, None, "2027-01-25T09:00:00+09:00", True, "HOLD"),
        ("late-D3", True, 3, "2027-01-24T09:00:00+09:00", False, "SILENT"),
        ("D0-on", True, 0, "2027-01-25T09:00:00+09:00", False, "ACTION"),
    ]
    for name, enabled, days, stamp, check, decision in cases:
        pref = Preference(
            ref=ref,
            version=1,
            reminder_enabled=enabled,
            reminder_days=days,
            tone="warm",
            confirmed_at=confirmed,
            updated_at=confirmed,
        )
        profile = PersonalProfile(
            owner_id="owner", profile_version=1, preferences=[pref], updated_at=confirmed
        )
        events = check_deadlines(
            [loan], [pref], datetime.fromisoformat(stamp), set(), count(1).__next__, replay_id=name
        )
        assert len(events) == 1, name
        plan = evaluate_deadline_graph(
            events[0], loan, profile, authorized_owner_id="owner", payment_check_required=check
        )
        assert plan["decision"] == decision, (name, plan)
        assert plan["artifact_kind"] is None or decision == "ACTION"
        print(name, decision, plan["reason"])
    print(f"{len(cases)}/{len(cases)} #19 producer + #20 policy checks")


if __name__ == "__main__":
    run()
