import json
import unittest
from pathlib import Path


class ReasonMappingTests(unittest.TestCase):
    def test_inventory_matches_unmapped(self):
        root = Path(__file__).parent
        manifest = json.loads((root / "expected_cases_v1_4.json").read_text())
        proposal = json.loads((root / "reason_mapping_proposal.json").read_text())
        pending = {c["id"] for c in manifest["cases"]
                   if c.get("reason_mapping_status") == "pending_shared_contract"}
        self.assertEqual(pending, set(proposal["entries"]))
        for row in proposal["entries"].values():
            self.assertIn(row["state"], {"existing", "conditional", "needs_contract", "needs_fixture"})
            self.assertTrue(row["basis"])
            if row["state"] in {"existing", "conditional"}:
                self.assertIsInstance(row["candidate"], str)
            else:
                self.assertIsNone(row["candidate"])
        self.assertEqual(proposal["status"], "proposal_not_shared_contract")
