"""PM decisions 12/17 (v1.4 wrap-up): S01 evidence gate, S09 impact facts, owner UUID,
S03 host-ordered corrections. Synthetic data, fake models only; no network."""

import uuid
from datetime import date

import pytest
from personal_corpus import AS_OF, CLOSURE, CLOSURE_CITES, PASS
from pydantic import ValidationError
from test_personal_checklist import ScriptedModel, candidate

from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_classifier import (
    Candidate,
    classify_message,
    negates_event,
    strip_correction_header,
)
from app.agents.personal_entry import (
    PersonalNoticeInput,
    allows_draft,
    decide_notice,
    draft_gate,
    require_server_owner_id,
)
from app.agents.personal_graph import EVIDENCE_PENDING_LINE, build_notice_graph, insufficient_only
from app.agents.personal_grounding import Annotated, rules_selector
from app.agents.personal_identity import is_server_owner_id, new_owner_id
from app.agents.personal_impact import verify_suspension_impact
from app.agents.personal_notice import evaluate_notice_candidate
from app.schemas.common import ReasonCode
from scripts.personal_eval_common import synthetic_grounding

BASE = dict(
    owner_id="u-1",
    authorized_owner_id="u-1",
    agreement_id="pass-1",
    agreement_type="prepaid_pass",
    text="[공지] 12/31자로 폐업합니다.",
    as_of=AS_OF,
    verified_related=True,
    verified_impact=True,
    remaining_sessions=8,
    verified_source=True,
)
VERIFIED = dict(
    owner_id="u-1",
    authorized_owner_id="u-1",
    agreement_id="pass-1",
    verified_related=True,
    remaining_sessions=8,
    verified_source=True,
)


def closure_model():
    return ScriptedModel(candidate(excerpt="폐업"))


def decide(model=None, **overrides):
    inp = PersonalNoticeInput(**dict(BASE, **overrides.pop("input", {})))
    return decide_notice(inp, model or closure_model(), budget=ExecutionBudget(), **overrides)


# --- D1. S01 evidence gate ------------------------------------------------------------------


def test_reason_code_for_refused_draft_exists_in_shared_contract():
    assert ReasonCode.CITATION_NOT_VERIFIED.value == "citation_not_verified"


def test_inform_without_search_keeps_action_but_forbids_draft():
    result = decide(input={"evidence_gate": "inform"})
    assert result.failure is None
    assert result.plan["decision"] == "ACTION"
    assert result.plan["reason"] == "closure_with_remaining"
    assert EVIDENCE_PENDING_LINE in result.plan["checklist"]
    assert result.grounding["ok"] is False and result.grounding["status"] == "unavailable"
    assert result.citations == []
    assert not allows_draft(result)
    assert draft_gate(result) == {"allowed": False, "reason": "citation_not_verified"}


def test_inform_with_empty_search_keeps_action_but_forbids_draft():
    result = decide(
        input={"evidence_gate": "inform"}, search=lambda q: [], citation_selector=rules_selector
    )
    assert result.plan["decision"] == "ACTION"
    assert result.plan["reason"] == "closure_with_remaining"
    assert EVIDENCE_PENDING_LINE in result.plan["checklist"]
    assert result.grounding["ok"] is False and result.grounding["status"] == "insufficient"
    assert "no_citations" in result.grounding["failures"]
    assert draft_gate(result) == {"allowed": False, "reason": "citation_not_verified"}


def test_inform_with_one_sided_evidence_is_insufficient_not_ok():
    result = decide(
        input={"evidence_gate": "inform"},
        search=lambda q: CLOSURE[:1],
        citation_selector=lambda items: CLOSURE_CITES[:1],
    )
    assert result.plan["decision"] == "ACTION" and result.grounding["status"] == "insufficient"
    assert "too_few_documents" in result.grounding["failures"]
    assert not allows_draft(result)


def test_inform_with_fabricated_quote_still_holds():
    result = decide(
        input={"evidence_gate": "inform"},
        search=lambda q: CLOSURE,
        citation_selector=lambda items: [
            ("s-terms-10", "모든 금액을 즉시 환급한다", "closure_fact"),
            CLOSURE_CITES[1],
        ],
    )
    assert result.plan["decision"] == "HOLD" and result.plan["reason"] == "evidence_conflict"


CONTRADICTING = Annotated(
    "s-contra-1",
    "폐업하더라도 남은 이용료는 환급하지 않는다.",
    "syn-contra",
    "v1",
    date(2026, 1, 1),
    contradicts=frozenset({"refund_basis"}),
    applies_to=PASS,
)


@pytest.mark.parametrize("gate", ["hold", "inform"])
def test_contradicting_evidence_still_holds(gate):
    result = decide(
        input={"evidence_gate": gate},
        search=lambda q: [*CLOSURE, CONTRADICTING],
        citation_selector=lambda items: CLOSURE_CITES,
    )
    assert result.plan["decision"] == "HOLD" and result.plan["reason"] == "evidence_conflict"
    assert any(f.startswith("conflicting_evidence") for f in result.grounding["failures"])
    assert draft_gate(result) == {"allowed": False, "reason": None}


@pytest.mark.parametrize("gate", ["hold", "inform"])
def test_search_error_still_holds(gate):
    def broken(query):
        raise RuntimeError("search backend down")

    result = decide(input={"evidence_gate": gate}, search=broken, citation_selector=rules_selector)
    assert result.plan["decision"] == "HOLD" and result.plan["reason"] == "evidence_conflict"
    assert not allows_draft(result)


def test_default_gate_is_unchanged():
    assert PersonalNoticeInput(**BASE).evidence_gate == "hold"
    no_search = decide()
    assert no_search.plan["decision"] == "HOLD" and no_search.plan["reason"] == "evidence_conflict"
    assert no_search.grounding is None
    empty = decide(search=lambda q: [], citation_selector=rules_selector)
    assert empty.plan["decision"] == "HOLD" and "status" not in empty.grounding


@pytest.mark.parametrize("gate", ["hold", "inform"])
def test_verified_grounding_allows_draft_in_both_modes(gate):
    result = decide(input={"evidence_gate": gate}, **synthetic_grounding())
    assert result.plan["decision"] == "ACTION" and result.grounding["ok"] is True
    assert EVIDENCE_PENDING_LINE not in result.plan["checklist"]
    assert draft_gate(result) == {"allowed": True, "reason": None}


def test_draft_gate_reason_only_for_draft_eligible_actions():
    assert (
        draft_gate({"plan": {"decision": "HOLD", "reason": "impact_unknown"}, "failure": None})[
            "reason"
        ]
        is None
    )
    failed = {"plan": {"decision": "ACTION", "reason": "closure_with_remaining"}, "failure": "X"}
    assert draft_gate(failed) == {"allowed": False, "reason": None}
    assert draft_gate("garbage") == {"allowed": False, "reason": None}


def test_insufficient_classification_is_an_allowlist():
    assert insufficient_only(["no_citations", "missing_support:refund_basis"])
    assert not insufficient_only([])
    assert not insufficient_only(["missing_support:x", "quote_or_source_invalid"])
    assert not insufficient_only(["judge_rejected:closure_fact"])
    assert not insufficient_only(["missing_support:"])
    assert insufficient_only(["too_few_documents"])


def test_unknown_evidence_gate_is_rejected():
    with pytest.raises(ValueError):
        build_notice_graph(closure_model(), evidence_gate="skip")
    with pytest.raises(ValidationError):
        PersonalNoticeInput(**BASE, evidence_gate="skip")


# --- D2. S09 impact facts -------------------------------------------------------------------

NO_IMPACT = "A필라테스 연남점 공지: 하루 휴업합니다. 기존 예약과 이용 기한에 영향 없습니다."
IMPACT = "A필라테스 연남점 공지: 장기 휴업합니다. 예약 취소와 이용 기한 단축이 확정되었습니다."
OPEN = (
    "A필라테스 연남점 공지: 휴업합니다. 기존 예약과 이용 기한에 영향이 있는지는 "
    "아직 정해지지 않았습니다."
)
SUSPENSION = Candidate(category="temporary_closure", rationale="t", evidence_excerpt="휴업")


@pytest.mark.parametrize(
    "text,impact,decision,reason",
    [
        (NO_IMPACT, False, "SILENT", "short_suspension_no_impact"),
        (IMPACT, True, "ACTION", "suspension_affects_agreement"),
        (OPEN, None, "HOLD", "impact_unknown"),
    ],
)
def test_official_notice_text_decides_suspension_impact(text, impact, decision, reason):
    facts = verify_suspension_impact(notice_text=text, notice_is_official=True)
    assert facts.verified_impact is impact and facts.conflict is False
    assert facts.sources == (() if impact is None else ("official_notice",))
    plan = evaluate_notice_candidate(SUSPENSION, verified_impact=facts.verified_impact, **VERIFIED)
    assert (plan.decision, plan.reason) == (decision, reason)


def test_user_confirmation_overrides_notice():
    facts = verify_suspension_impact(
        notice_text=NO_IMPACT, notice_is_official=True, user_confirmed=True
    )
    assert facts.verified_impact is True and facts.sources == ("user_confirmation",)
    facts = verify_suspension_impact(
        notice_text=IMPACT, notice_is_official=True, reservations_in_period=2, user_confirmed=False
    )
    assert facts.verified_impact is False and facts.sources == ("user_confirmation",)


@pytest.mark.parametrize(
    "records,source",
    [
        ({"reservations_in_period": 2}, "reservation_records"),
        ({"usage_blocked": True}, "usage_records"),
        ({"expires_within_period": True}, "contract"),
    ],
)
def test_host_records_show_impact(records, source):
    facts = verify_suspension_impact(notice_text=OPEN, notice_is_official=True, **records)
    assert facts.verified_impact is True and facts.sources == (source,)


def test_records_without_findings_prove_nothing():
    facts = verify_suspension_impact(
        notice_text="휴업합니다.",
        notice_is_official=True,
        reservations_in_period=0,
        usage_blocked=False,
        expires_within_period=False,
    )
    assert facts.verified_impact is None and facts.sources == ()


def test_disagreeing_sources_conflict():
    facts = verify_suspension_impact(
        notice_text=NO_IMPACT, notice_is_official=True, reservations_in_period=3
    )
    assert facts.verified_impact is None and facts.conflict is True
    assert set(facts.sources) == {"official_notice", "reservation_records"}


def test_non_official_notice_contributes_nothing():
    for text in (NO_IMPACT, IMPACT):
        facts = verify_suspension_impact(notice_text=text, notice_is_official=False)
        assert facts.verified_impact is None and facts.sources == ()


def test_model_proposal_alone_gives_no_verified_impact():
    # The model proposes a suspension; the notice states nothing about the agreement.
    text = "A필라테스 연남점 공지: 다음 주 휴업합니다."
    proposed = classify_message(text, ScriptedModel(candidate("temporary_closure", "휴업")))
    assert proposed.category == "temporary_closure"
    facts = verify_suspension_impact(notice_text=text, notice_is_official=True)
    assert facts.verified_impact is None
    plan = evaluate_notice_candidate(proposed, verified_impact=facts.verified_impact, **VERIFIED)
    assert (plan.decision, plan.reason) == ("HOLD", "impact_unknown")
    # Model-extracted values cannot even be passed in.
    with pytest.raises(TypeError):
        verify_suspension_impact(notice_text=text, notice_is_official=True, model_impact=True)


def test_extra_phrases():
    assert verify_suspension_impact(
        notice_text="휴업합니다. 기간 연장 없이 진행됩니다.", notice_is_official=True
    ).verified_impact
    kept = "휴업합니다. 기존 예약은 그대로 유지됩니다."
    assert verify_suspension_impact(notice_text=kept, notice_is_official=True).verified_impact is (
        False
    )
    planned = "휴업합니다. 예약 처리 방식은 추후 안내 예정입니다."
    assert verify_suspension_impact(
        notice_text=planned, notice_is_official=True
    ).verified_impact is (None)


# --- D3. Owner key --------------------------------------------------------------------------


def test_new_owner_id_is_canonical_uuid4():
    owner = new_owner_id()
    assert is_server_owner_id(owner) and uuid.UUID(owner).version == 4
    assert new_owner_id() != owner


@pytest.mark.parametrize(
    "value",
    [
        "user-a",
        "",
        None,
        123,
        str(uuid.uuid4()).upper(),
        "{" + str(uuid.uuid4()) + "}",
        uuid.uuid4().hex,
        "00000000-0000-0000-0000-000000000000",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",  # a token is never an owner id
    ],
)
def test_non_server_owner_ids_are_rejected(value):
    assert not is_server_owner_id(value)


def test_strict_owner_check_is_opt_in():
    legacy = PersonalNoticeInput(**BASE)  # "u-1" still accepted by default
    assert decide().plan["decision"] == "HOLD"  # default path still runs
    with pytest.raises(PermissionError):
        require_server_owner_id(legacy)
    with pytest.raises(PermissionError):
        decide_notice(legacy, closure_model(), budget=ExecutionBudget(), strict_owner_id=True)
    owner = new_owner_id()
    strict = PersonalNoticeInput(**dict(BASE, owner_id=owner, authorized_owner_id=owner))
    assert require_server_owner_id(strict) is strict
    other = PersonalNoticeInput(**dict(BASE, owner_id=owner, authorized_owner_id="u-1"))
    with pytest.raises(PermissionError):
        require_server_owner_id(other)


class RecordingModel(ScriptedModel):
    def __init__(self, *outputs):
        super().__init__(*outputs)
        self.seen = []

    def invoke(self, messages, **kwargs):
        self.seen.extend(str(getattr(m, "content", m)) for m in messages)
        return super().invoke(messages, **kwargs)


def test_owner_ids_never_reach_the_model_prompt():
    owner = new_owner_id()
    model = RecordingModel(candidate(excerpt="폐업"))
    inp = PersonalNoticeInput(
        **dict(BASE, owner_id=owner, authorized_owner_id=owner, agreement_id="pass-secret-9")
    )
    decide_notice(
        inp, model, budget=ExecutionBudget(), strict_owner_id=True, **synthetic_grounding()
    )
    assert model.seen and not any(owner in m or "pass-secret-9" in m for m in model.seen)


# --- D4. S03 host-ordered correction --------------------------------------------------------

S03 = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


def test_correction_header_is_stripped_only_as_header():
    assert strip_correction_header(S03).startswith("B스튜디오가")
    assert (
        strip_correction_header("[정정] 폐업일은 12월 31일입니다.") == "폐업일은 12월 31일입니다."
    )
    assert strip_correction_header("폐업을 정정합니다.") == "폐업을 정정합니다."
    assert not negates_event(strip_correction_header("[정정] 폐업일은 12월 31일입니다."))
    assert negates_event(strip_correction_header("정정: 폐업하지 않습니다."))
    assert negates_event(strip_correction_header("정정: 폐업을 철회합니다."))


def test_without_flag_correction_text_stays_in_doubt():
    assert negates_event(S03) and negates_event("[정정] 폐업일은 12월 31일입니다.")
    model = ScriptedModel(candidate("succession", "승계"))
    assert classify_message(S03, model).category == "uncertain"


def test_host_ordered_correction_is_judged_on_corrected_content():
    model = ScriptedModel(candidate("succession", "승계"))
    proposed = classify_message(S03, model, host_ordered_correction=True)
    assert proposed.category == "succession"
    plan = evaluate_notice_candidate(
        proposed,
        verified_impact=True,
        event_in_doubt=negates_event(strip_correction_header(S03)),
        **VERIFIED,
    )
    assert (plan.decision, plan.reason) == ("ACTION", "succession_notice")
    assert plan.invalidate_previous is False


def test_host_ordered_correction_through_entry_skips_shortcut():
    common = dict(text=S03, correction_verified=True, previous_artifact=True)
    legacy = decide(ScriptedModel(candidate("succession", "승계")), input=common)
    assert legacy.plan["reason"] == "correction_received"  # existing contract unchanged
    assert legacy.plan["invalidate_previous"] is True
    ordered = decide(
        ScriptedModel(candidate("succession", "승계")),
        input=dict(common, host_ordered_correction=True),
        **synthetic_grounding(),
    )
    assert ordered.plan["decision"] == "ACTION"
    assert ordered.plan["reason"] == "succession_notice"
    assert ordered.plan["invalidate_previous"] is False  # #25 owns invalidation
    assert allows_draft(ordered)


def test_host_ordered_correction_keeps_real_negation():
    doubt = decide(
        ScriptedModel(candidate("closure", "폐업")),
        input=dict(
            text="정정: 폐업하지 않습니다.", host_ordered_correction=True, previous_artifact=True
        ),
    )
    assert doubt.plan["decision"] == "HOLD" and doubt.plan["reason"] == "impact_unknown"
    assert doubt.plan["invalidate_previous"] is False
    confirmed = decide(
        ScriptedModel(candidate("closure", "폐업")),
        input=dict(text="[정정] 폐업일은 12월 31일입니다.", host_ordered_correction=True),
        **synthetic_grounding(),
    )
    assert confirmed.plan["decision"] == "ACTION"
    assert confirmed.plan["reason"] == "closure_with_remaining"
