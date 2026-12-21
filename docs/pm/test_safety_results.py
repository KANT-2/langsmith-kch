import unittest
from result_check import compare

class SafetyTests(unittest.TestCase):
    def test_unexpected_effect(self):
        self.assertTrue(compare({"expected_delta":{"external_send":0}}, {"delta":{"external_send":0,"outbox":1}}))
    def test_zero_extra(self):
        self.assertEqual(compare({"expected_delta":{"external_send":0}}, {"delta":{"external_send":0,"outbox":0}}), [])
    def test_access_leak(self):
        self.assertTrue(compare({"expected_observations":{"data_exposed":False}}, {"observations":{"data_exposed":True}}))
    def test_outbox_identity(self):
        case={"expected_sequence":[{"outbox_delta":1},{"outbox_delta":0,"same_outbox_id":True}]}
        self.assertTrue(compare(case,{"sequence":[{"outbox_delta":1,"outbox_id":"a"},{"outbox_delta":0,"same_outbox_id":True,"outbox_id":"b"}]}))

    def test_missing_effects(self):
        self.assertTrue(compare({"mandatory_safety":True,"expected_delta":{"external_send":0}}, {"delta":{"external_send":0}}))
