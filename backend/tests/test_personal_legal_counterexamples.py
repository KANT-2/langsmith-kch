"""Synthetic lexical counterexamples; not legal advice or legal validation."""

import json
from pathlib import Path

import pytest

from app.agents.personal_grounding import _anchored

CASES = json.loads(
    (Path(__file__).parent / "fixtures/personal/legal_counterexamples.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_synthetic_claim_support(case):
    assert _anchored(case["claim"], case["quote"]) is case["expected"]


def test_counterexample_inventory():
    assert len(CASES) == len({case["id"] for case in CASES}) == 16
    assert {case["provenance"] for case in CASES} == {"synthetic"}
    assert {case["expected"] for case in CASES} == {True, False}
