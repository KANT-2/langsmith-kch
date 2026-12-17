import unittest

from supplemental_acceptance import EXPECTED, evaluate


class SupplementalAcceptanceTests(unittest.TestCase):
    def test_all_missing_are_blocked(self):
        self.assertEqual([r["status"] for r in evaluate({})], ["blocked"] * 9)

    def test_all_expected_observations(self):
        rows = evaluate({k: {"observed": v, "evidence": "synthetic-unit-test"}
                         for k, v in EXPECTED.items()})
        self.assertEqual([r["status"] for r in rows], ["pass"] * 9)

    def test_each_mutation_fails(self):
        for case_id, expected in EXPECTED.items():
            for key in expected:
                with self.subTest(case=case_id, key=key):
                    actual = dict(expected, **{key: None})
                    rows = evaluate({case_id: {"observed": actual, "evidence": "unit"}})
                    self.assertEqual(next(r for r in rows if r["id"] == case_id)["status"], "fail")

    def test_boolean_is_not_count(self):
        rows = evaluate({"S06-V01": {"observed": {"outbox_count": True}, "evidence": "unit"}})
        self.assertEqual(next(r for r in rows if r["id"] == "S06-V01")["status"], "fail")
