import tempfile
import unittest
from pathlib import Path
from evaluation_runtime import run_case, paired_hash

class RuntimeTests(unittest.TestCase):
    def test_observed_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            result=run_case({"id":"x","expected_decision":"HOLD"},{"input":{"x":1}},lambda _:{"decision":"ACTION"},folder)
            self.assertEqual(result["status"],"fail")
            self.assertTrue(Path(folder,result["run_id"]+".json").exists())
    def test_error(self):
        with tempfile.TemporaryDirectory() as folder:
            def broken(_):
                raise RuntimeError("private")
            self.assertEqual(run_case({"id":"x"},{"input":{"x":1}},broken,folder)["status"],"execution_error")
    def test_pair(self):
        self.assertEqual(paired_hash({"tone":"warm","amount":1},["tone"]),paired_hash({"tone":"plain","amount":1},["tone"]))
        self.assertNotEqual(paired_hash({"amount":1},[]),paired_hash({"amount":2},[]))

    def test_answer_in_nested_input_rejected(self):
        from evaluation_runtime import validate_fixture
        with self.assertRaises(ValueError):
            validate_fixture({"input":{"nested":[{"expected_decision":"ACTION"}]}})

    def test_nested_pair_variation(self):
        self.assertEqual(paired_hash({"preference":{"tone":"warm","goal":"end"}}, ["preference.tone"]),
                         paired_hash({"preference":{"tone":"plain","goal":"end"}}, ["preference.tone"]))

    def test_pair_gate_uses_manifest_not_fixture_exclusions(self):
        from evaluation_runtime import evaluate_pairs

        manifest = {"pairs": [{"id": "tone", "members": ["a", "b"], "vary": "tone"}]}
        fixtures = {
            "a": {"input": {"tone": "warm", "amount": 100}},
            "b": {"input": {"tone": "plain", "amount": 100}},
        }
        metadata = dict(model_hash="m", model_config_hash="c", prompt_hash="p",
                        corpus_hash="r", mode="live", status="pass")
        records = [dict(metadata, case_id=i) for i in ("a", "b")]
        self.assertEqual(evaluate_pairs(manifest, fixtures, records)[0]["status"], "pass")
        fixtures["b"]["input"]["amount"] = 200
        fixtures["b"]["vary"] = ["tone", "amount"]
        self.assertEqual(evaluate_pairs(manifest, fixtures, records)[0]["status"], "fail")
        self.assertEqual(evaluate_pairs(manifest, fixtures, records[:1])[0]["status"], "not_run")

    def test_pair_gate_rejects_mixed_modes(self):
        from evaluation_runtime import evaluate_pairs
        manifest = {"pairs": [{"id": "goal", "members": ["a", "b"], "vary": "goal"}]}
        fixtures = {"a": {"input": {"goal": "one"}}, "b": {"input": {"goal": "two"}}}
        m = dict(model_hash="m", model_config_hash="c", prompt_hash="p", corpus_hash="r",
                 status="pass")
        records = [dict(m, case_id="a", mode="live"), dict(m, case_id="b", mode="replay")]
        self.assertEqual(evaluate_pairs(manifest, fixtures, records)[0]["status"], "fail")

    def test_acceptance_requires_service_evidence_not_requested_mode(self):
        from evaluation_runtime import execution_evidence, digest
        fixture={"input":{"x":1},"mode":"live"}
        record={"mode":"live","input_hash":digest(fixture)}
        self.assertTrue(execution_evidence({}, record))
        proof={"mode":"live","scope":"service","backend_commit":"a"*40,
               "fixture_hash":digest(fixture)}
        self.assertEqual(execution_evidence({"execution_evidence":proof}, record), [])
        proof["scope"]="policy"
        self.assertTrue(execution_evidence({"execution_evidence":proof}, record))

    def test_adapter_wall_limit(self):
        from evaluation_runtime import IsolatedAdapter
        with self.assertRaises(TimeoutError):
            IsolatedAdapter("test_evaluation_runtime:slow_adapter", 0.15)({"input":{"x":1}})

    def test_adapter_process_returns_observed_values(self):
        from evaluation_runtime import IsolatedAdapter
        result=IsolatedAdapter("test_evaluation_runtime:echo_adapter", 10)({"input":{"x":1}})
        self.assertEqual(result,{"observed":1})


def slow_adapter(_):
    import time
    time.sleep(5)


def echo_adapter(fixture):
    return {"observed": fixture["input"]["x"]}

class IndependentEvidenceTests(unittest.TestCase):
    def test_forged_or_unverified_receipt_cannot_pass(self):
        from evaluation_runtime import digest
        from uuid import uuid4
        fixture = {"input": {"x": 1}, "mode": "replay"}
        metrics = dict(model_calls=0, tool_calls=0, input_tokens=0, output_tokens=0)
        proof = dict(mode="replay", scope="service", backend_commit="a"*40,
                     fixture_hash=digest(fixture), replay_id="demo",
                     service_run_id=str(uuid4()))
        actual = dict(decision="HOLD", metrics=metrics, execution_evidence=proof)
        case = dict(id="x", expected_decision="HOLD")
        with tempfile.TemporaryDirectory() as output:
            self.assertEqual(run_case(case, fixture, lambda _: actual, output)["status"], "fail")
            def reader(proof, record):
                return dict(proof, case_id="x", status="completed", metrics=metrics,
                            actual_hash=record["actual_hash"])
            row = run_case(case, fixture, lambda _: actual, output, evidence_reader=reader)
            self.assertEqual(row["status"], "pass")
            self.assertTrue(row["independent_verified"])
            def mismatch(proof, record):
                return dict(reader(proof, record), fixture_hash="b"*64)
            self.assertEqual(run_case(case, fixture, lambda _: actual, output,
                                     evidence_reader=mismatch)["status"], "fail")
