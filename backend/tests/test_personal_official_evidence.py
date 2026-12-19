"""Regression tests for official evaluation evidence gates."""

from types import SimpleNamespace

from scripts.run_personal_live_eval import FIXTURE_FILES, gates


def test_missing_baseline_arm_cannot_pass_error_gate():
    args = SimpleNamespace(
        min_classifier_accuracy=0.95,
        min_pipeline_accuracy=0.95,
        max_error_rate=0.05,
        official=False,
    )
    steps = {
        "pipeline": {"single_call": {"summary": {"count": 1, "execution_errors": 0}}},
    }
    result = gates(steps, args, {})
    assert not result["single_call_error_rate"]["passed"]
    assert not result["pipeline_single_call_complete"]["passed"]


def test_official_rejects_reused_trace_ids():
    args = SimpleNamespace(
        min_classifier_accuracy=0.95,
        min_pipeline_accuracy=0.95,
        max_error_rate=0.05,
        official=True,
    )
    meta = {
        "commit": "a" * 40,
        "dirty": False,
        "provenance_error": False,
        "langsmith_runs": {
            "rows": 2,
            "rows_without_run_id": 0,
            "reported": 1,
            "verified": 1,
            "missing": [],
        },
    }
    assert not gates({}, args, meta)["official_langsmith_runs"]["passed"]


def test_synthetic_corpus_is_in_provenance():
    assert "synthetic_corpus.json" in FIXTURE_FILES
