"""Strict acceptance aggregation regression checks; no service or provider calls."""
import unittest

from api_acceptance_v14 import matrix


def row(case, actual=None, full_scope=False):
    definition = {"cases": [{"id": "c", **case}], "required_case_ids": ["c"]}
    evidence = {} if actual is None else {"c": {"actual": actual, "full_scope": full_scope}}
    return matrix(definition, evidence)[0]


class Acceptance(unittest.TestCase):
    def test_partial_zero_cannot_clear_unobserved_effects(self):
        case = {"expected_decision": "HOLD", "expected_delta": {"outbox": 0, "external_send": 0}}
        assert row(case, {"decision": "HOLD", "delta": {"outbox": 0}})["status"] == "blocked"


    def test_observed_side_effect_regression_is_not_hidden_by_missing_evidence(self):
        case = {"expected_delta": {"outbox": 0, "external_send": 0}}
        result = row(case, {"delta": {"outbox": 1}})
        assert result["status"] == "fail" and result["unobserved"] == ["delta.external_send: missing"]


    def test_citation_absence_and_unobserved_provenance_are_different(self):
        case = {"minimum_verified_citations": 3}
        assert row(case, {})["status"] == "blocked"
        assert row(case, {"verified_citations": []})["status"] == "fail"


    def test_no_promotion_without_explicit_full_scope(self):
        assert row({"expected_decision": "SILENT"}, {"decision": "SILENT"})["status"] == "blocked"
        assert row({"expected_decision": "SILENT"}, {"decision": "SILENT"}, True)["status"] == "pass"

    def test_transition_row_without_decision_is_not_missing(self):
        # 상태 전이 행(expected_decision null)은 판단값 없음이 정상 (stub_pack_runner와 같은 규칙)
        case = {"check_type": "transition", "expected_decision": None,
                "expected_delta": {"external_send": 0},
                "expected_observations": {"completed": True}}
        facts = {"delta": {"external_send": 0}, "observations": {"completed": True}}
        assert row(case, facts, True)["status"] == "pass"

    def test_extra_mismatches_from_loan_invariants_fail_the_case(self):
        case = {"expected_decision": "SILENT", "expected_delta": {"external_send": 0}}
        evidence = {"c": {"actual": {"decision": "SILENT", "delta": {"external_send": 0}},
                    "full_scope": True, "extra_mismatches": ["silent_notification"]}}
        definition = {"cases": [{"id": "c", **case}], "required_case_ids": ["c"]}
        result = matrix(definition, evidence)[0]
        assert result["status"] == "fail" and "silent_notification" in result["mismatches"]
