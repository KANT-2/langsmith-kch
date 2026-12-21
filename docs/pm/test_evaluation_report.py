import unittest

from evaluation_report import summarize


class ReportTests(unittest.TestCase):
    def test_modes_and_missing_metrics(self):
        report = summarize([
            {"mode": "stub", "status": "pass", "elapsed_ms": 10},
            {"mode": "stub", "status": "fail", "elapsed_ms": 20},
            {"mode": "live", "status": "pass", "elapsed_ms": 30,
             "metrics": {"input_tokens": 5, "output_tokens": 7}},
        ])
        self.assertEqual(report["stub"]["latency_ms"], {"p50": 10, "p95": 20})
        self.assertEqual(report["stub"]["token_samples"], 0)
        self.assertEqual(report["live"]["tokens"]["p95"], 12)

class ComparisonTests(unittest.TestCase):
    def test_matched_only(self):
        from evaluation_report import compare_runs
        a = dict(case_id="a", input_hash="h1", mode="live", status="pass")
        b = dict(case_id="b", input_hash="h2", mode="live", status="fail")
        result = compare_runs([a,b], [dict(a,status="fail"),dict(b,input_hash="changed")])
        self.assertEqual(result["regressions"], ["a"])
        self.assertEqual(result["baseline_only"], 1)
        self.assertEqual(result["candidate_only"], 1)
