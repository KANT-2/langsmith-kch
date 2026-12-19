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


# Development cases (PN-12..PN-43) the deterministic guard cannot handle, with the
# reason. Recorded here instead of weakening the guard; currently none.
KNOWN_LIMITATIONS: dict[str, str] = {}
GUARDED = [c for c in CASES if c["id"] not in KNOWN_LIMITATIONS]


def test_public_notice_fixture_records_sources():
    assert len(CASES) >= 29
    for case in CASES:
        assert case["url"].startswith("https://")
        assert case["source"] and case["text"] and case["kind"].startswith("verbatim")


def test_known_limitations_are_real_fixture_cases_with_reasons():
    ids = {case["id"] for case in CASES}
    assert all(key in ids and reason.strip() for key, reason in KNOWN_LIMITATIONS.items())


@pytest.mark.parametrize("case", GUARDED, ids=[c["id"] for c in GUARDED])
def test_public_notice_event_doubt(case):
    assert negates_event(case["text"]) is case["expected_event_in_doubt"]
    result = classify_message(case["text"], ProposesEvent(case["text"]))
    expected = "uncertain" if case["expected_event_in_doubt"] else result.category
    assert result.category == expected
    if not case["expected_event_in_doubt"]:
        assert result.category in {"closure", "temporary_closure"}


@pytest.mark.parametrize(
    "text",
    [
        "폐업을 없던 일로 하겠습니다.",
        "폐업 결정을 거둬들였습니다.",
        "폐업하려던 계획을 접었습니다.",
        "폐업은 백지화되었습니다.",
        "폐업 공지는 잘못 게시된 것입니다.",
        "폐업 공지는 오류였습니다.",
        "폐업이 무산되었습니다.",
        "계속 영업합니다. 폐업 안내는 무효입니다.",
        "폐업은 연기되었습니다.",
        "폐업 안 합니다.",
        "폐업 안 해요.",
        "확정되지 않은 폐업 계획입니다.",
        "문을 닫지 않습니다.",
        "잘못 안내된 폐업 공지를 바로잡습니다.",
        "지난 안내는 무효입니다.",
        "오늘부터 정상 영업합니다.",
        "폐업 공지를 내렸다가 영업을 재개했습니다.",
        "지금까지처럼 정상 영업합니다.",
    ],
)
def test_retraction_and_postponement_variants_put_event_in_doubt(text):
    """Postponed, withdrawn or mistaken events are not confirmed events: HOLD."""
    assert negates_event(text) is True
    assert classify_message(text, ProposesEvent(text)).category == "uncertain"


@pytest.mark.parametrize(
    "text",
    [
        "강남점은 폐업하며 연남점은 정상 운영합니다.",
        "본점은 정상 영업하고 부산점은 폐점합니다.",
        "폐점 전까지는 정상 운영합니다.",
        "3월 말까지 정상 영업 후 폐점합니다.",
        "휴관 후 3월 2일부터 정상 운영합니다.",
        "3월 31일 폐업합니다. 기존 회원권은 무효 처리됩니다.",
        "시스템 오류로 인해 임시 휴관합니다.",
        "예약은 모두 취소되며 폐업일은 3월 31일입니다.",
        "검토 끝에 폐업을 결정했습니다.",
    ],
)
def test_normal_operation_or_cue_on_other_scope_keeps_event(text):
    """Normal operation elsewhere, before the event or after a temporary closure."""
    assert negates_event(text) is False
