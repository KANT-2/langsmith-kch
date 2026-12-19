import unittest
from types import SimpleNamespace as NS

from app.agents.personal_notice import evaluate_notice_candidate

BASE = {
    "owner_id": "a",
    "authorized_owner_id": "a",
    "agreement_id": "pass-a",
    "verified_related": True,
    "verified_impact": True,
    "remaining_sessions": 32,
    "verified_source": True,
}


class NoticePolicyTests(unittest.TestCase):
    def test_s09_impact_branches(self):
        for impact, decision in [(False, "SILENT"), (True, "ACTION"), (None, "HOLD")]:
            plan = evaluate_notice_candidate(
                NS(category="temporary_closure"), **dict(BASE, verified_impact=impact)
            )
            self.assertEqual(plan.decision, decision)
            self.assertIsNone(plan.artifact_kind)

    def test_no_llm_verified_financial_facts(self):
        plan = evaluate_notice_candidate(
            NS(category="closure"), **dict(BASE, remaining_sessions=None)
        )
        self.assertEqual(plan.decision, "HOLD")
        plan = evaluate_notice_candidate(
            NS(category="closure"), **dict(BASE, verified_source=False)
        )
        self.assertEqual(plan.reason, "missing_notice_source")

    def test_succession_paired(self):
        for goal, expected in [
            ("continue_using", "continuation_terms"),
            ("want_to_end", "refund_review"),
        ]:
            plan = evaluate_notice_candidate(
                NS(category="succession"), **dict(BASE, goal=goal, goal_confirmed=True)
            )
            self.assertEqual(plan.recommendation, expected)
            self.assertEqual(plan.reason, "succession_notice")

    def test_scope_and_duplicate(self):
        with self.assertRaises(PermissionError):
            evaluate_notice_candidate(NS(category="closure"), **dict(BASE, authorized_owner_id="b"))
        self.assertEqual(
            evaluate_notice_candidate(
                NS(category="closure"), **dict(BASE, exact_duplicate=True)
            ).decision,
            "SILENT",
        )

    def test_new_closure_requires_notice_candidate(self):
        plan = evaluate_notice_candidate(NS(category="closure"), **BASE)
        self.assertEqual(plan.reason, "closure_with_remaining")
        self.assertEqual(plan.decision, "ACTION")
