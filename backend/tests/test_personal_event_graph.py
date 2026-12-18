"""Real LangGraph execution with a deterministic structured-output test double."""

import unittest
from types import SimpleNamespace

from test_personal_contract import objects

from app.agents.personal_graph import build_notice_graph, evaluate_deadline_graph

VERIFIED = {
    "owner_id": "a",
    "authorized_owner_id": "a",
    "agreement_id": "pass-a",
    "verified_related": True,
    "verified_impact": True,
    "remaining_sessions": 32,
    "verified_source": True,
}


class StructuredModelDouble:
    """A provider double that accepts the run limits and reports usage, as the graph
    always bounds the classifier (a default budget when none is given)."""

    def __init__(self, excerpt="휴업"):
        self.calls = 0
        self.excerpt = excerpt
        self.include_raw = False

    def model_copy(self, *, update):
        for key, value in update.items():
            setattr(self, key, value)
        return self

    def with_structured_output(self, schema, **kwargs):
        self.include_raw = kwargs.get("include_raw", False)
        return self

    def invoke(self, messages):
        self.calls += 1
        parsed = {
            "category": "temporary_closure",
            "rationale": "fixture",
            "evidence_excerpt": self.excerpt,
        }
        if not self.include_raw:
            return parsed
        usage = SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 20})
        return {"parsed": parsed, "raw": usage}


class EventGraphTests(unittest.TestCase):
    def test_s09_real_graph(self):
        # A RAG-required ACTION without verified grounding is HOLD (server-side rule).
        for impact, expected in [(True, "HOLD"), (False, "SILENT"), (None, "HOLD")]:
            with self.subTest(impact=impact):
                model = StructuredModelDouble()
                result = build_notice_graph(model).invoke(
                    {"text": "휴업 안내", "verified": dict(VERIFIED, verified_impact=impact)}
                )
                self.assertEqual(result["plan"]["decision"], expected)
                self.assertEqual(model.calls, 1)
                self.assertIsNone(result["plan"]["artifact_kind"])

    def test_precheck_skips_model(self):
        for changes, reason in [
            ({"verified_source": False}, "missing_notice_source"),
            ({"remaining_sessions": 0}, "no_remaining_sessions"),
            ({"exact_duplicate": True}, "duplicate_event"),
            ({"verified_related": False}, "unrelated_event"),
        ]:
            model = StructuredModelDouble()
            result = build_notice_graph(model).invoke(
                {"text": "휴업 안내", "verified": dict(VERIFIED, **changes)}
            )
            self.assertEqual(result["plan"]["reason"], reason)
            self.assertEqual(model.calls, 0)

    def test_cross_owner_skips_model(self):
        model = StructuredModelDouble()
        with self.assertRaises(PermissionError):
            build_notice_graph(model).invoke(
                {"text": "휴업 안내", "verified": dict(VERIFIED, authorized_owner_id="b")}
            )
        self.assertEqual(model.calls, 0)

    def test_unbudgeted_graph_still_bounds_the_classifier(self):
        """No budget given: the classifier runs under a default budget, never unbounded."""

        class Unboundable:
            calls = 0

            def with_structured_output(self, schema, **kwargs):
                return self

            def invoke(self, messages):
                Unboundable.calls += 1
                return {"category": "closure", "rationale": "x", "evidence_excerpt": "휴업"}

        from app.agents.personal_graph import run_notice_graph

        out = run_notice_graph(
            build_notice_graph(Unboundable()), {"text": "휴업 안내", "verified": VERIFIED}
        )
        self.assertEqual(out["plan"]["decision"], "HOLD")
        self.assertEqual(out["failure"], "ValueError")
        self.assertEqual(Unboundable.calls, 0)
        model = StructuredModelDouble()
        result = build_notice_graph(model).invoke({"text": "휴업 안내", "verified": VERIFIED})
        self.assertEqual(model.max_retries, 0)
        self.assertEqual(model.max_tokens, 512)
        self.assertEqual(result["classifier_usage"]["input_tokens"], 100)

    def test_blank_or_fabricated_excerpt_holds(self):
        for excerpt in (" ", "없는 근거"):
            result = build_notice_graph(StructuredModelDouble(excerpt)).invoke(
                {"text": "휴업 안내", "verified": VERIFIED}
            )
            self.assertEqual(result["plan"]["decision"], "HOLD")
            self.assertIsNone(result["plan"]["artifact_kind"])

    def test_deadline_graph_and_stale_offset(self):
        from datetime import datetime

        event, loan, profile = objects()
        self.assertEqual(
            evaluate_deadline_graph(event, loan, profile, authorized_owner_id="owner")["decision"],
            "ACTION",
        )
        event.as_of = datetime.fromisoformat("2027-01-25T09:00:00+09:00")
        profile.preferences[0].reminder_days = 0
        plan = evaluate_deadline_graph(event, loan, profile, authorized_owner_id="owner")
        self.assertEqual(plan["decision"], "SILENT")
        loan.status = "cancelled"
        plan = evaluate_deadline_graph(event, loan, profile, authorized_owner_id="owner")
        self.assertEqual(plan["reason"], "inactive_agreement")

    def test_decline_does_not_leak_across_agreements(self):
        event, loan, profile = objects()
        for owner, agreement, expected in [
            ("owner", "loan", "SILENT"),
            ("owner", "other", "ACTION"),
        ]:
            plan = evaluate_deadline_graph(
                event,
                loan,
                profile,
                authorized_owner_id="owner",
                declined_cycles=[(owner, agreement, 1, "2027-01-25")],
            )
            self.assertEqual(plan["decision"], expected)


def test_classifier_reports_observed_token_usage():
    from types import SimpleNamespace

    from app.agents.personal_classifier import classify_message

    class MeteredDouble:
        def with_structured_output(self, schema, **kwargs):
            assert kwargs == {"include_raw": True}
            return self

        def invoke(self, _messages):
            return {
                "parsed": {
                    "category": "closure",
                    "rationale": "fixture",
                    "evidence_excerpt": "종료",
                },
                "raw": SimpleNamespace(usage_metadata={"input_tokens": 21, "output_tokens": 9}),
            }

    usage = {}
    assert classify_message("운영 종료", MeteredDouble(), usage=usage).category == "closure"
    assert usage == {"model_calls": 1, "input_tokens": 21, "output_tokens": 9}
