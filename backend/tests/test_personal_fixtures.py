"""Policy-level fixtures, not API, DB, browser or model evidence."""

import json
import unittest
from pathlib import Path

from app.agents.personal_identity import event_order, semantic_key
from app.agents.personal_policy import evaluate

FIXTURES = Path(__file__).parent / "fixtures" / "personal"


class FixtureTests(unittest.TestCase):
    def test_independent_policy_inputs(self):
        inputs = json.loads((FIXTURES / "inputs.json").read_text())
        expected = json.loads((FIXTURES / "expected_plans.json").read_text())
        self.assertEqual(set(inputs), set(expected))
        for case_id, data in inputs.items():
            with self.subTest(case=case_id):
                plan = evaluate(data)
                for field, value in expected[case_id].items():
                    self.assertEqual(getattr(plan, field), value)
                if plan.decision != "ACTION":
                    self.assertIsNone(plan.artifact_kind)
                if plan.decision == "HOLD":
                    self.assertTrue(plan.checklist)

    def test_identity_does_not_cross_boundaries(self):
        args = dict(
            owner_id="a",
            agreement_id="x",
            kind="notice",
            verified_facts={"date": "2027-01-25", "notice": " 종료  안내 "},
            terms_version=1,
        )
        self.assertEqual(
            semantic_key(**args),
            semantic_key(
                **dict(args, verified_facts={"date": "2027-01-25", "notice": "종료 안내"})
            ),
        )
        for field, value in [
            ("owner_id", "b"),
            ("agreement_id", "y"),
            ("kind", "loan_message"),
            ("terms_version", 2),
        ]:
            self.assertNotEqual(semantic_key(**args), semantic_key(**dict(args, **{field: value})))

    def test_event_order(self):
        self.assertEqual(
            event_order("2027-01-21T12:00:00+09:00", "2027-01-22T12:00:00+09:00"), "older"
        )
        self.assertEqual(
            event_order("2027-01-21T12:00:00", "2027-01-22T12:00:00+09:00"), "uncertain"
        )
