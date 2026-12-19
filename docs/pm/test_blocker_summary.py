import unittest

from stub_pack_runner import EXIT_COMPLETE, EXIT_FAILED, EXIT_INCOMPLETE, acceptance, blocker_summary


class BlockerSummaryTests(unittest.TestCase):
    def test_counts_owners_and_mandatory_cases(self):
        rows = [
            {"case_id": "S01", "status": "pass"},
            {"case_id": "S13", "status": "blocked", "missing": ["loan_api", "record_repayment"]},
            {"case_id": "S07", "status": "blocked", "missing": ["browser_action"]},
            {"case_id": "S09", "status": "fail", "mismatches": ["decision"]},
        ]
        manifest = [{"id": "S13", "mandatory_safety": True}, {"id": "S09", "mandatory_safety": True}]
        out = blocker_summary(rows, manifest)
        self.assertEqual(out["blocked_cases"], 2)
        self.assertEqual(out["by_missing_capability"]["loan_api"], 1)
        self.assertEqual(out["capability_owner"]["browser_action"], "UX/UI")
        self.assertEqual(out["mandatory_safety_blocked"], ["S13"])
        self.assertEqual(out["mandatory_safety_failed"], ["S09"])
        self.assertFalse(out["acceptance_complete"])


class AcceptanceExitTests(unittest.TestCase):
    def counts(self, **kw):
        base = {"pass": 0, "fail": 0, "execution_error": 0, "blocked": 0, "not_run": 0}
        return {**base, **kw}

    def test_partial_run_without_failures_is_not_a_pass(self):
        out = acceptance(self.counts(**{"pass": 19, "blocked": 74}), 93)
        self.assertEqual(out["exit_code"], EXIT_INCOMPLETE)
        self.assertEqual(out["full_acceptance"]["status"], "incomplete")
        self.assertEqual(out["partial_run"]["pass_rate_of_executed"], 1.0)

    def test_any_failure_fails(self):
        out = acceptance(self.counts(**{"pass": 19, "fail": 3, "blocked": 71}), 93)
        self.assertEqual(out["exit_code"], EXIT_FAILED)
        self.assertEqual(out["full_acceptance"]["not_passed"], 74)

    def test_only_full_pass_is_complete(self):
        self.assertEqual(acceptance(self.counts(**{"pass": 93}), 93)["exit_code"], EXIT_COMPLETE)
        self.assertEqual(acceptance(self.counts(**{"pass": 92, "not_run": 1}), 93)["exit_code"],
                         EXIT_INCOMPLETE)
        self.assertEqual(acceptance(self.counts(), 0)["exit_code"], EXIT_INCOMPLETE)


if __name__ == "__main__":
    unittest.main()
