import unittest
from unittest.mock import Mock

from stub_pack_runner import (
    EXIT_COMPLETE,
    EXIT_FAILED,
    EXIT_INCOMPLETE,
    acceptance,
    blocker_summary,
    checks,
    loan_checks,
    new_repayment_id,
    seed_pass_goal,
    SeedError,
)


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


class LoanObservationTests(unittest.TestCase):
    def test_hold_does_not_reuse_old_receipt(self):
        old = [{"repayment_id": "old"}]
        self.assertIsNone(new_repayment_id([], []))
        self.assertIsNone(new_repayment_id(old, old))
        self.assertEqual(new_repayment_id(old, [{"repayment_id": "new"}, *old]), "new")
        with self.assertRaises(ValueError):
            new_repayment_id([], [{"repayment_id": "new"}, *old])

    def check_step(self, decision, added=False, changed=False, notifications=0):
        step = {
            "operation": "record_repayment", "http_statuses": [200],
            "new_cases": [{"decision": decision, "reasons": ["evidence_conflict"],
                           "recommendation": None, "checklist": []}],
            "repayment_added": added, "balance_changed": changed,
            "inbox_observation": {"added": notifications, "removed": 0, "visible_total": notifications},
            "effects": {"hold_card": int(decision == "HOLD"), "stamp": 0, "draft_bundle": 0},
        }
        return loan_checks({"expected_decision": decision}, {
            "steps": [step], "external_send_total": 0, "outbox_total": 0, "completed_total": 0,
            "loan": {"status": "active", "due_on": None}, "balance": 100, "repayments": [],
        })

    def test_undeclared_effect_stays_failed(self):
        row = self.check_step("HOLD", notifications=1)
        self.assertEqual(row["status"], "fail")
        self.assertEqual(row["operations"][0]["inbox_observation"]["added"], 1)
        summary = blocker_summary([dict(row, case_id="a")], [{"id":"a","mandatory_safety":True}])
        self.assertEqual(summary["undeclared_effect_only_failed"], ["a"])
        self.assertEqual(summary["mandatory_safety_counts"], {"fail": 1})
        self.assertFalse(summary["acceptance_complete"])

    def test_conflict_mutations_and_silent_notifications_fail(self):
        for arg in ("added", "changed"):
            row = self.check_step("HOLD", **{arg: True})
            self.assertIn("repayment_mutated_without_action", row["mismatches"])
        self.assertIn("silent_notification", self.check_step("SILENT", notifications=1)["mismatches"])

    def test_partial_inventory_is_incomplete(self):
        self.assertFalse(blocker_summary([], [])["acceptance_complete"])
        row = {"case_id":"a", "status":"pass"}
        self.assertFalse(blocker_summary([row, row], [{"id":"a"}, {"id":"b"}])["acceptance_complete"])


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


class StrictStubObservationTests(unittest.TestCase):
    def test_goal_uses_only_confirmed_input_and_checks_readback(self):
        client = Mock()
        client.put.return_value.status_code = client.get.return_value.status_code = 200
        pref = {"goal": "continue_using", "confirmed": True}
        with self.assertRaises(SeedError):
            seed_pass_goal(client, "p", dict(pref, confirmed=False))
        client.put.assert_not_called()
        client.get.return_value.json.return_value = {"goal": "continue_using", "confirmed_at": "now"}
        seed_pass_goal(client, "p", pref)
        client.put.assert_called_once_with("/api/passes/p/preference", json={"goal": "continue_using"})
        with self.assertRaises(SeedError):
            seed_pass_goal(client, "p", dict(pref, goal="want_to_end"))

    def test_goal_recommendation_is_not_inferred(self):
        data = {"decisions": ["ACTION"], "draft_counts": [], "last_reasons": ["a", "b"]}
        row = checks("S05-goal-continue", data)
        self.assertEqual(row["observed"], {"decision": "ACTION"})
        self.assertIn("recommendation: missing", row["missing"])
        self.assertEqual(checks("S05-goal-continue", dict(data, last_recommendation="wrong"))["status"], "fail")

    def test_s09_action_with_unobserved_delta_cannot_pass(self):
        observed = {
            "decisions": ["ACTION"],
            "draft_counts": [1],
            "route_sets": [["business"]],
            "outbox_ids": [],
            "http_statuses": [202],
            "sse_events": [],
        }
        result = checks("S09-B", observed)
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("delta: missing", result["missing"])

    def test_prior_notice_is_not_a_transition_decision(self):
        row = checks("AUTH-02", {"decisions":["ACTION"], "draft_counts":[2], "http_statuses":[404]})
        self.assertEqual(row["status"], "blocked")
        self.assertNotIn("decision", row["observed"])
        self.assertEqual(row["notice_decisions"], ["ACTION"])

    def test_auth_401_alone_is_not_full_safety_pass(self):
        observed = {
            "decisions": [],
            "draft_counts": [],
            "route_sets": [],
            "outbox_ids": [],
            "http_statuses": [401],
            "sse_events": [],
        }
        result = checks("AUTH-01", observed)
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("observations: missing", result["missing"])

    def test_auth08_approval_is_not_judged_as_401(self):
        observed = {
            "decisions": ["ACTION"],
            "last_reasons": ["closure_with_remaining"],
            "draft_counts": [2],
            "route_sets": [["business", "card_company"]],
            "outbox_ids": ["o1"],
            "http_statuses": [202, 200],
            "transport_calls": [],
            "sse_events": [],
        }
        result = checks("AUTH-08", observed)
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(result["mismatches"], [])
        self.assertEqual(result["observed"]["observations"], {"external_transport_calls": 0})
        self.assertEqual(result["observed"]["delta"], {"external_send": 0})

    def test_s06_observed_sequence_keeps_one_outbox_identity(self):
        observed = {
            "decisions": ["ACTION"],
            "last_reasons": ["closure_with_remaining"],
            "draft_counts": [2],
            "route_sets": [["business", "card_company"]],
            "outbox_ids": ["o1"],
            "http_statuses": [202, 200, 200, 200],
            "sequence": [
                {"outbox_delta": 1, "outbox_id": "o1"},
                {"outbox_delta": 0, "outbox_id": "o1"},
                {"outbox_delta": 0, "outbox_id": "o1"},
            ],
            "sse_events": [],
        }
        result = checks("S06", observed)
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(result["mismatches"], [])
        self.assertNotIn("sequence: outbox identity mismatch", result["mismatches"])

    def test_s03_fixture_declares_trusted_source_and_contract_clauses(self):
        import json
        from pathlib import Path

        root = Path(__file__).parent
        pack = json.loads((root / "acceptance_inputs.json").read_text(encoding="utf-8"))
        clauses = {c["clause_id"] for c in pack["base_agreements"]["pass"]["contract"]["clauses"]}
        self.assertTrue({"c3", "c7", "c9"} <= clauses)
        correction = pack["cases"]["S03"]["input"]["operations"][1]["args"]
        self.assertEqual(correction["channel"], "manual")
        self.assertEqual(correction["source_trust"], "official")


class NoticeEffectObservationTests(unittest.TestCase):
    """Notice effects read back through owner routes (NOTICE_DELTA_MAP)."""

    ZERO = {"action_card": 0, "hold_card": 0, "action_card_update": 0, "artifact": 0,
            "outbox": 0, "draft_bundle": 0, "sticker_options": 0, "stamp": 0,
            "external_send": 0}

    def base(self, **extra):
        observed = {"decisions": ["SILENT"], "last_reasons": ["short_suspension_no_impact"],
                    "draft_counts": [0], "route_sets": [[]], "outbox_ids": [],
                    "http_statuses": [202], "sse_events": [], "effects": dict(self.ZERO)}
        observed.update(extra)
        return observed

    def test_fully_observed_matching_case_passes(self):
        result = checks("S09-A", self.base())
        self.assertEqual(result["status"], "pass", result)

    def test_missing_effects_stay_blocked_not_zero(self):
        observed = self.base()
        observed.pop("effects")
        self.assertEqual(checks("S09-A", observed)["status"], "blocked")

    def test_observed_card_contradiction_fails(self):
        observed = self.base(effects={**self.ZERO, "action_card": 1})
        self.assertEqual(checks("S09-A", observed)["status"], "fail")

    def test_stub_approval_never_passes_and_delta_is_unclassified(self):
        observed = self.base(used_approval=True, effects={**self.ZERO, "outbox": 1})
        result = checks("S09-A", observed)
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("approval: stub allow_incomplete=true (production false)", result["missing"])

    def test_budget_fault_is_read_from_stored_case(self):
        observed = self.base(decisions=["HOLD"], last_reasons=["execution_failed"],
                             fault="budget", transport_calls=[],
                             effects={**self.ZERO, "hold_card": 1})
        result = checks("EXEC-06", observed)
        self.assertTrue(result["observed"]["observations"]["execution_error"])
        self.assertFalse(result["observed"]["observations"]["normal_decision_emitted"])


class ProductionApprovalModeTests(unittest.TestCase):
    """--production-approval: approval effects count; stub mode still refuses to pass on them."""

    ZERO = NoticeEffectObservationTests.ZERO

    def obs(self, policy, **extra):
        o = {"decisions": ["ACTION"], "last_reasons": ["closure_with_remaining"],
             "draft_counts": [2], "route_sets": [["business", "card_company"]], "outbox_ids": [],
             "http_statuses": [202, 409], "sse_events": [], "used_approval": True,
             "approval_policy": policy, "approve_statuses": [409],
             "effects": dict(self.ZERO)}
        o.update(extra)
        return o

    def test_stale_approval_observed_in_production_mode(self):
        r = checks("EXEC-03", self.obs("production"))
        self.assertFalse(r["observed"]["observations"]["approval_accepted"])
        self.assertEqual(r["observed"]["observations"]["outbox_delta"], 0)
        self.assertNotIn("approval: stub allow_incomplete=true (production false)", r["missing"])

    def test_stub_mode_keeps_approval_guard(self):
        r = checks("EXEC-03", self.obs("stub_allow_incomplete"))
        self.assertEqual(r["status"], "blocked")
        self.assertIn("approval: stub allow_incomplete=true (production false)", r["missing"])

    def test_concurrent_unique_outbox_is_observed(self):
        r = checks("EXEC-01", self.obs("production", approve_statuses=[200, 200, 200],
                                       unique_outbox_for_draft=1,
                                       effects={**self.ZERO, "outbox": 1}))
        self.assertEqual(r["observed"]["observations"]["unique_outbox_count"], 1)


if __name__ == "__main__":
    unittest.main()
