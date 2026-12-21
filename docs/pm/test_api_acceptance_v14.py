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
