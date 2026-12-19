"""Invalid quality thresholds must fail before any provider call."""

import pytest

from scripts.run_personal_live_eval import main


@pytest.mark.parametrize(
    "flag",
    ["--min-classifier-accuracy", "--min-pipeline-accuracy", "--max-error-rate"],
)
@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "-0.1", "1.1"])
def test_invalid_threshold_rejected(flag, value):
    with pytest.raises(SystemExit) as exc:
        main(["--model", "openai:test", "--dry-run", f"{flag}={value}"])
    assert exc.value.code == 2
