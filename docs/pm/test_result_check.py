import unittest
from result_check import compare, paired_metadata_errors

class ResultTests(unittest.TestCase):
    def test_match(self):
        self.assertEqual(compare({"expected_decision":"SILENT","expected_delta":{"outbox":0}}, {"decision":"SILENT","delta":{"outbox":0}}), [])
    def test_false_pass(self):
        self.assertTrue(compare({"expected_decision":"HOLD"}, {"decision":"ACTION"}))
    def test_missing_ui(self):
        self.assertTrue(compare({"expected_ui":{"active_card":False}}, {"ui":{}}))
    def test_sequence(self):
        self.assertTrue(compare({"expected_sequence":[{"outbox_delta":1},{"outbox_delta":0}]}, {"sequence":[{"outbox_delta":1},{"outbox_delta":1}]}))
    def test_bool_not_int(self):
        self.assertTrue(compare({"expected_delta":{"outbox":0}}, {"delta":{"outbox":False}}))
    def test_pair_missing_metadata(self):
        self.assertTrue(paired_metadata_errors([{},{}]))
    def test_pair_match(self):
        m = dict(model="m", model_config_hash="a", prompt_hash="b", corpus_hash="c", fixed_input_hash="d")
        self.assertEqual(paired_metadata_errors([m,m.copy()]), [])
    def test_pair_mismatch(self):
        m = dict(model="m", model_config_hash="a", prompt_hash="b", corpus_hash="c", fixed_input_hash="d")
        self.assertTrue(paired_metadata_errors([m,dict(m,prompt_hash="e")]))

if __name__ == "__main__":
    unittest.main()

class CitationTests(unittest.TestCase):
    def test_s01_distinct_verified_citations(self):
        case={"minimum_verified_citations":3}
        self.assertTrue(compare(case,{"verified_citations":["a","a","b"]}))
        self.assertTrue(compare(case,{}))
        self.assertEqual(compare(case,{"verified_citations":["a","b","c"]}),[])
