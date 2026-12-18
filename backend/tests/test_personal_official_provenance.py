from types import SimpleNamespace

from scripts.run_personal_live_eval import gates


def test_official_gate_rejects_missing_or_invalid_commit():
    args = SimpleNamespace(
        official=True,
        min_classifier_accuracy=0.95,
        min_pipeline_accuracy=0.95,
        max_error_rate=0.05,
    )
    for commit in (None, "", "x" * 40):
        meta = {"commit": commit, "dirty": False, "provenance_error": False}
        assert not gates({}, args, meta)["official_provenance"]["passed"]
    meta = {"commit": "a" * 40, "dirty": False, "provenance_error": False}
    assert gates({}, args, meta)["official_provenance"]["passed"]
