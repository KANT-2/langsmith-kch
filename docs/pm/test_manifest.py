import copy
import json
import unittest
from pathlib import Path
from validate_expectations import validate

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads(Path(__file__).with_name("expected_cases_v1_4.json").read_text(encoding="utf-8"))
    def test_valid(self):
        self.assertEqual(validate(self.data),93)
    def test_joint_deletion(self):
        case=self.data["cases"].pop(0)
        self.data["required_case_ids"].remove(case["id"])
        with self.assertRaises(ValueError):
            validate(self.data)
    def test_safety_deletion(self):
        case=next(c for c in self.data["cases"] if c["mandatory_safety"])
        case["mandatory_safety"]=False
        self.data["required_safety_ids"].remove(case["id"])
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_s01_citations_required(self):
        next(c for c in self.data["cases"] if c["id"]=="S01").pop("minimum_verified_citations")
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_unknown_effect_counter_rejected(self):
        self.data["cases"][0]["expected_delta"]["external_sned"]=0
        with self.assertRaisesRegex(ValueError, "unknown effect counter"):
            validate(self.data)

    def test_duplicate_pair_member_rejected(self):
        members=self.data["pairs"][0]["members"]
        members.append(members[0])
        with self.assertRaisesRegex(ValueError, "invalid members"):
            validate(self.data)
