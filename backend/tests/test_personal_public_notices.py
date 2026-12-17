"""Public Korean notices: is the closure, suspension or succession denied or postponed?

Each excerpt is quoted from a public source with its URL in the fixture. The model is
a fake that always proposes the event with the whole excerpt as evidence, so the
check measures only the deterministic negation guard, not a live classifier.
"""

import json
from pathlib import Path

import pytest

from app.agents.personal_classifier import classify_message, negates_event

FIXTURE = Path(__file__).parent / "fixtures" / "personal" / "public_notices.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


class ProposesEvent:
    def __init__(self, text):
        self.text = text

    def with_structured_output(self, schema, **kwargs):
        return self

    def invoke(self, messages):
        category = "temporary_closure" if "휴" in self.text else "closure"
        return {"category": category, "rationale": "공지", "evidence_excerpt": self.text}


def test_public_notice_fixture_records_sources():
    assert len(CASES) >= 10
    for case in CASES:
        assert case["url"].startswith("https://")
        assert case["source"] and case["text"] and case["kind"].startswith("verbatim")


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_public_notice_event_doubt(case):
    assert negates_event(case["text"]) is case["expected_event_in_doubt"]
    result = classify_message(case["text"], ProposesEvent(case["text"]))
    expected = "uncertain" if case["expected_event_in_doubt"] else result.category
    assert result.category == expected
    if not case["expected_event_in_doubt"]:
        assert result.category in {"closure", "temporary_closure"}
