"""Deadline, preference, and repayment regressions outside the 93-case pack."""

import unittest

from app.agents.personal_policy import cycle_key, evaluate

D0 = dict(
    owner_id="o",
    authorized_owner_id="o",
    agreement_id="a",
    kind="deadline",
    principal=1000000,
    due_on="2027-01-25",
    terms_version=1,
    interest_kind="none_explicit",
    interest_basis="verified",
    as_of="2027-01-25T09:00:00+09:00",
    trigger_offset=0,
)


class PolicyRegressions(unittest.TestCase):
    def test_unknown_d0_is_not_delinquency(self):
        plan = evaluate(D0)
        self.assertEqual(
            (plan.decision, plan.reason, plan.artifact_kind), ("SILENT", "reminder_off", None)
        )
        plan = evaluate(dict(D0, payment_check_required=True))
        self.assertEqual(
            (plan.decision, plan.reason, plan.artifact_kind),
            ("HOLD", "payment_check_required", None),
        )

    def test_d0_check_respects_cycle_suppression_even_after_tone_change(self):
        key = cycle_key("o", "a", 1, "2027-01-25")
        for name, reason in (
            ("declined_cycles", "declined_this_cycle"),
            ("responded_cycles", "already_responded"),
            ("sent_cycles", "duplicate_event"),
        ):
            with self.subTest(name=name):
                data = dict(
                    D0,
                    payment_check_required=True,
                    preference=dict(
                        confirmed=True, reminder_enabled=True, reminder_days=0, tone="warm"
                    ),
                    **{name: [key]},
                )
                plan = evaluate(data)
                self.assertEqual((plan.decision, plan.reason), ("SILENT", reason))
                self.assertEqual(evaluate(dict(data, terms_version=2)).decision, "HOLD")

    def test_completed_reopened_only_for_verified_contradiction(self):
        facts = dict(D0, kind="repayment", completed=True)
        self.assertEqual(evaluate(dict(facts, verified_balance=100)).reason, "already_completed")
        plan = evaluate(dict(facts, repayment_verified=True, verified_balance=100))
        self.assertEqual((plan.decision, plan.reason), ("HOLD", "evidence_conflict"))
        self.assertTrue(plan.invalidate_previous)

    def test_zero_without_two_confirmations_stays_on_hold(self):
        plan = evaluate(dict(D0, kind="repayment", repayment_verified=True, verified_balance=0))
        self.assertEqual((plan.decision, plan.reason), ("HOLD", "waiting_other_confirmation"))

    def test_default_tone_requires_explicit_boolean_confirmation(self):
        from test_personal_contract import objects

        from app.agents.personal_contract import deadline_facts

        event, loan, profile = objects()
        self.assertIsNone(
            deadline_facts(
                event, loan, profile, authorized_owner_id="owner", default_tone_confirmed="false"
            )["confirmed_default_tone"]
        )
        self.assertEqual(
            deadline_facts(
                event, loan, profile, authorized_owner_id="owner", default_tone_confirmed=True
            )["confirmed_default_tone"],
            "plain",
        )
