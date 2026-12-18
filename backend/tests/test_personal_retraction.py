"""Retracted, denied or postponed notices through the #20 entry (synthetic data).

A notice that takes back an event must never yield a draft, and when the event had
already produced a draft or an approval, that artifact must be invalidated: the plan
says so and the approval snapshot's notice version makes the old approval stale.
"""

import pytest
from personal_corpus import AS_OF
from test_personal_checklist import ScriptedModel, candidate

from app.agents.personal_approval import ApprovalSnapshot, approval_current
from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_entry import PersonalNoticeInput, allows_draft, decide_notice
from scripts.personal_eval_common import synthetic_grounding

BASE = dict(
    owner_id="u-1",
    authorized_owner_id="u-1",
    agreement_id="pass-1",
    agreement_type="prepaid_pass",
    as_of=AS_OF,
    verified_related=True,
    verified_impact=True,
    remaining_sessions=8,
    verified_source=True,
)
RETRACTIONS = [
    "[공지] 폐업 안 합니다. 계속 영업해요.",
    "[공지] 폐업이 무산되었습니다.",
    "[공지] 폐업 안내는 무효입니다.",
    "[공지] 폐업은 연기되었습니다.",
    "[공지] 폐업 공지는 잘못 게시된 것입니다.",
]


def decide(text, category="closure", **extra):
    model = ScriptedModel(candidate(category=category, excerpt="폐업"))
    inp = PersonalNoticeInput(text=text, **BASE, **extra)
    return decide_notice(inp, model, budget=ExecutionBudget(), **synthetic_grounding())


@pytest.mark.parametrize("text", RETRACTIONS)
def test_retraction_read_as_closure_never_allows_draft(text):
    result = decide(text)
    assert result.failure is None
    assert result.plan["decision"] == "HOLD"
    assert allows_draft(result) is False


@pytest.mark.parametrize("text", RETRACTIONS)
@pytest.mark.parametrize("category", ["closure", "uncertain", "unrelated"])
def test_retraction_after_a_draft_invalidates_it(text, category):
    result = decide(text, category=category, previous_artifact=True)
    assert result.plan["decision"] == "HOLD"
    assert result.plan["invalidate_previous"] is True
    assert allows_draft(result) is False


def test_verified_correction_through_entry_invalidates_previous():
    result = decide("폐업 안내를 철회합니다. 정상 영업합니다.", correction_verified=True)
    assert result.plan["invalidate_previous"] is True
    assert result.plan["reason"] == "correction_received"
    assert allows_draft(result) is False


def test_confirmed_closure_with_previous_artifact_is_unchanged():
    # A second, still-confirmed closure notice is not a retraction.
    plain = decide("[공지] 12/31자로 폐업합니다.")
    again = decide("[공지] 12/31자로 폐업합니다.", previous_artifact=True)
    assert plain.plan == again.plan
    assert again.plan["invalidate_previous"] is False


def test_input_flags_are_strict_booleans():
    with pytest.raises(ValueError):
        PersonalNoticeInput(text="폐업", **BASE, correction_verified="yes")
    with pytest.raises(ValueError):
        PersonalNoticeInput(text="폐업", **BASE, previous_artifact=1)


def test_approval_for_draft_on_retracted_notice_is_stale():
    approved = ApprovalSnapshot("u-1", "pass-1", 1, 1, 1, "closure-draft", notice_version=1)
    retracted = ApprovalSnapshot("u-1", "pass-1", 1, 1, 1, "closure-draft", notice_version=2)
    assert approval_current(approved, approved, owner_id="u-1") is True
    assert approval_current(approved, retracted, owner_id="u-1") is False
    with pytest.raises(ValueError, match="invalid version"):
        ApprovalSnapshot("u-1", "pass-1", 1, 1, 1, "h", notice_version=-1)
    with pytest.raises(ValueError, match="invalid version"):
        ApprovalSnapshot("u-1", "pass-1", 1, 1, 1, "h", notice_version=True)
