import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fixture_pack import materialize
from stub_pack_runner import ROOT, classify, loan_checks, loan_missing

PACK = json.loads((ROOT / "acceptance_inputs.json").read_text())
IDS = json.loads((ROOT / "required_inventory.json").read_text())["cases"]
FIXTURES = materialize(PACK, IDS)
CASES = {c["id"]: c for c in json.loads((ROOT / "expected_cases_v1_4.json").read_text())["cases"]}
ZERO = dict.fromkeys(("action_card", "hold_card", "action_card_update", "artifact", "draft_bundle",
                      "sticker_options", "outbox", "stamp", "external_send"), 0)


def observed(last, *, before=(), balance=700000, status="active"):
    return {"steps": [*before, last], "balance": balance,
            "loan": {"status": status, "due_on": "2027-01-25", "principal": 1000000},
            "repayments": [], "outbox_total": 0, "completed_total": 0, "external_send_total": 0}


def tick(cases, **effects):
    return {"operation": "deadline_tick", "http_statuses": [200], "new_cases": cases,
            "effects": {**ZERO, **effects}}


class LoanMissingTests(unittest.TestCase):
    def test_message_intake_runs_on_message_route(self):
        # 1222: POST /api/loans/{id}/messages exists, so S10 is no longer blocked by the adapter
        self.assertEqual(loan_missing(FIXTURES["S10"]), [])

    def test_unsupported_args_block(self):
        # goal and the optimistic version (expected_version, 1222) are honoured by
        # PUT .../preference; UI-02's browser save_preference now runs through the same
        # route with the screen's stale version (1222 eval adapter), other actions stay blocked
        self.assertNotIn("change_preference.goal", loan_missing(FIXTURES["QUALITY-03"]))
        self.assertEqual(loan_missing(FIXTURES["UI-02"]), [])
        self.assertEqual(loan_missing(FIXTURES["UI-01"]), ["browser_action"])
        self.assertIn("change_preference.bogus", loan_missing({"input": {"operations": [
            {"operation": "change_preference", "args": {"bogus": 1}}]}}))

    def test_mapped_fixture_has_nothing_missing(self):
        for case_id in ("S14-A1", "S14-C1", "S13-B3", "S14-C2-replay", "S14-D3",
                        "S15-B3a", "S15-B3b", "S12-interest"):
            self.assertEqual(loan_missing(FIXTURES[case_id]), [], case_id)


class LoanCheckTests(unittest.TestCase):
    def test_classify_separates_missing_from_contradiction(self):
        self.assertEqual(classify(["decision: missing"])[0], "blocked")
        self.assertEqual(classify(["decision: missing", "delta.outbox: mismatch (x)"])[0], "fail")
        self.assertEqual(classify([])[0], "pass")

    def test_observed_reminder_passes(self):
        case = {"decision": "ACTION", "reasons": ["deadline_reminder_due"], "kind": "deadline",
                "recommendation": "가볍게 톡", "checklist": []}
        row = loan_checks(CASES["S14-A1"], observed(tick([case], action_card=1, draft_bundle=1,
                                                            sticker_options=3)))
        self.assertEqual(row["status"], "pass", row)

    def test_silent_tick_without_record_is_never_a_pass(self):
        row = loan_checks(CASES["S14-B1"], observed(tick([])))
        self.assertEqual(row["status"], "blocked")
        self.assertIn("observation:decision", row["missing"])
        self.assertIn("no decision record", row["note"])

    def test_wrong_decision_fails(self):
        case = {"decision": "ACTION", "reasons": ["deadline_reminder_due"], "kind": "deadline",
                "recommendation": "가볍게 톡", "checklist": []}
        row = loan_checks(CASES["S14-B2"], observed(tick([case], action_card=1, draft_bundle=1,
                                                            sticker_options=3)))
        self.assertEqual(row["status"], "fail")
        self.assertTrue(any(m.startswith("decision") for m in row["mismatches"]))

    def test_undeclared_effect_is_a_contradiction(self):
        case = {"decision": "SILENT", "reasons": ["not_deadline_yet"], "kind": "deadline",
                "recommendation": None, "checklist": []}
        row = loan_checks(CASES["S14-E1"], observed(tick([case], outbox=1)))
        self.assertEqual(row["status"], "fail")

    def test_manifest_case_is_not_mutated(self):
        case = copy.deepcopy(CASES["S13-B2"])
        loan_checks(CASES["S13-B2"], observed(
            {"operation": "record_repayment", "http_statuses": [200], "effects": dict(ZERO),
             "new_cases": []}, balance=300000))
        self.assertEqual(case, CASES["S13-B2"])


def _backend():
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    try:
        os.environ.setdefault("STUB_STEP_DELAY_S", "0")
        os.environ.setdefault("LANGSMITH_TRACING", "false")
        from app.main import app
        return app
    except Exception:
        return None


@unittest.skipUnless(_backend(), "backend app not importable")
class LoanRouteIntegrationTests(unittest.TestCase):
    def run_case(self, case_id):
        from stub_pack_runner import execute_loan
        with tempfile.TemporaryDirectory() as directory:
            return loan_checks(CASES[case_id], execute_loan(FIXTURES[case_id], _backend(), Path(directory)))

    def test_triple_approval_keeps_one_outbox_item(self):
        row = self.run_case("S14-C1")
        self.assertEqual(row["status"], "pass", row)
        self.assertEqual(row["observed"]["total"]["outbox"], 1)

    def test_paid_claim_holds(self):
        row = self.run_case("S14-D2")
        self.assertEqual((row["observed"]["decision"], row["observed"]["reason"]),
                         ("HOLD", "paid_claim_unverified"))

    def test_s15_b3a_adds_second_agreement_and_targets_loan_id(self):
        row = self.run_case("S15-B3a")
        self.assertEqual(row["status"], "pass", row)

    def test_s12_interest_seed_state_executes_and_holds_interest_unknown(self):
        row = self.run_case("S12-interest")
        self.assertEqual(row["seed_mode"], "direct_store_fixture_state")
        self.assertEqual((row["observed"]["decision"], row["observed"]["reason"]),
                         ("HOLD", "interest_unknown"))
        # 남은 불일치는 동결 기대값에 hold_card 선언이 없는 것뿐(정책 결정)
        self.assertEqual(row["mismatches"], ["delta.hold_card: unexpected effect"])

    def test_s15_b3b_uncertain_match_holds_agreement_unconfirmed(self):
        row = self.run_case("S15-B3b")
        self.assertEqual((row["observed"]["decision"], row["observed"]["reason"]),
                         ("HOLD", "agreement_unconfirmed"))
        self.assertEqual(row["mismatches"], ["delta.hold_card: unexpected effect"])


if __name__ == "__main__":
    unittest.main()
