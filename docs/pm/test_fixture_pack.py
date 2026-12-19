import json
import unittest
from pathlib import Path

from evaluation_runtime import paired_hash
from fixture_pack import materialize, readiness

ROOT=Path(__file__).parent

class FixturePackTests(unittest.TestCase):
    def setUp(self):
        self.pack=json.loads((ROOT/"acceptance_inputs.json").read_text())
        self.ids=json.loads((ROOT/"required_inventory.json").read_text())["cases"]
        self.fixtures=materialize(self.pack,self.ids)

    def test_all_93_inputs_and_capability_gate(self):
        self.assertEqual(len(self.fixtures),93)
        self.assertEqual(readiness(self.fixtures,[])["host_capability_ready"],0)
        capabilities={o["operation"] for f in self.fixtures.values() for o in f["input"]["operations"]}
        self.assertEqual(readiness(self.fixtures,capabilities)["host_capability_ready"],93)

    def test_pair_fixed_inputs(self):
        manifest=json.loads((ROOT/"expected_cases_v1_4.json").read_text())
        for p in manifest["pairs"]:
            # history pairs vary the materialized agreement; others vary a preference field.
            paths=[p["vary"]] if p["vary"]=="agreement" else ["preference."+p["vary"]]
            if p["vary"]=="reminder_enabled":
                paths.append("preference.reminder_days")
            self.assertEqual(len({paired_hash(self.fixtures[i]["input"],paths) for i in p["members"]}),1,p["id"])
            if p["vary"]=="agreement":
                self.assertEqual(len({json.dumps(self.fixtures[i]["input"]["agreement"],sort_keys=True) for i in p["members"]}),len(p["members"]),p["id"])

    def test_missing_or_answer_bearing_input_rejected(self):
        self.pack["cases"].pop("S01")
        with self.assertRaises(ValueError):
            materialize(self.pack,self.ids)
        self.pack["cases"]["S01"]={"input":{"expected":"ACTION"}}
        with self.assertRaises((ValueError,KeyError)):
            materialize(self.pack,self.ids)
