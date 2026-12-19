"""Runs in backend CI with project dependencies installed."""

import unittest

from app.agents.personal_graph import build_personal_graph


class GraphIntegrationTests(unittest.TestCase):
    def test_graph_invokes_policy(self):
        graph = build_personal_graph()
        result = graph.invoke(
            {
                "facts": {
                    "owner_id": "a",
                    "authorized_owner_id": "a",
                    "agreement_id": "pass-a",
                    "kind": "notice",
                    "related": False,
                }
            }
        )
        self.assertEqual(result["plan"]["decision"], "SILENT")
