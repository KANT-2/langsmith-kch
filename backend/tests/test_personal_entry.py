"""Host graph <-> Personal contract: namespaced state, no bleed between events."""

from typing import TypedDict

import pytest
from personal_corpus import AS_OF, CLOSURE, CLOSURE_CITES
from pydantic import ValidationError
from test_personal_checklist import ScriptedModel, candidate

from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_entry import (
    PersonalNoticeInput,
    allows_draft,
    decide_notice,
    personal_node,
)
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


class HostState(TypedDict, total=False):
    plan: str  # host-owned keys with names Personal must never touch
    citations: list
    case_id: str
    personal_input: dict
    personal: dict


def host_graph(model, **deps):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(HostState)
    deps = deps or synthetic_grounding()
    g.add_node("personal", personal_node(model, budget_factory=ExecutionBudget, **deps))
    g.add_edge(START, "personal")
    g.add_edge("personal", END)
    return g.compile(checkpointer=InMemorySaver())


def test_input_contract_rejects_unknown_or_invalid_fields():
    with pytest.raises(ValidationError):
        PersonalNoticeInput(**BASE, amount_to_refund=1920000)  # model/host cannot smuggle facts
    with pytest.raises(ValidationError):
        PersonalNoticeInput(**dict(BASE, as_of="12/21"))
    with pytest.raises(ValidationError):
        PersonalNoticeInput(**dict(BASE, remaining_sessions=-1))


def test_host_keys_untouched_and_result_namespaced():
    graph = host_graph(ScriptedModel(candidate(excerpt="폐업")))
    cfg = {"configurable": {"thread_id": "t1"}}
    out = graph.invoke(
        {"plan": "host-plan", "citations": ["host"], "case_id": "c1", "personal_input": BASE}, cfg
    )
    assert out["plan"] == "host-plan" and out["citations"] == ["host"] and out["case_id"] == "c1"
    assert out["personal"]["plan"]["decision"] == "ACTION" and allows_draft(out["personal"])


def test_next_event_fully_replaces_previous_result():
    graph = host_graph(ScriptedModel(candidate(excerpt="폐업")))
    cfg = {"configurable": {"thread_id": "t2"}}
    first = graph.invoke({"personal_input": BASE}, cfg)["personal"]
    second = graph.invoke({"personal_input": dict(BASE, exact_duplicate=True)}, cfg)["personal"]
    assert first["plan"]["decision"] == "ACTION"
    assert second["plan"]["decision"] == "SILENT" and second["classifier_usage"] == {}
    assert not allows_draft(second)


def test_failure_and_ungrounded_results_never_allow_drafts():
    failed = decide_notice(
        PersonalNoticeInput(**BASE), ScriptedModel(TimeoutError("p")), budget=ExecutionBudget()
    )
    assert failed.failure == "TimeoutError" and not allows_draft(failed)
    legal = PersonalNoticeInput(**dict(BASE, unresolved_legal_question=True))
    ungrounded = decide_notice(
        legal,
        ScriptedModel(candidate(excerpt="폐업")),
        budget=ExecutionBudget(),
        search=lambda q: CLOSURE,
        citation_selector=lambda items: CLOSURE_CITES[:1],
    )
    assert ungrounded.plan["decision"] == "HOLD" and not allows_draft(ungrounded)
    grounded = decide_notice(
        legal,
        ScriptedModel(candidate(excerpt="폐업")),
        budget=ExecutionBudget(),
        search=lambda q: CLOSURE,
        citation_selector=lambda items: CLOSURE_CITES,
    )
    assert grounded.grounding["ok"] and allows_draft(grounded)


def test_rag_required_action_never_drafts_without_grounding():
    from app.agents.personal_entry import PersonalResult

    ungrounded = PersonalResult(
        plan={"decision": "ACTION", "reason": "closure_with_remaining"}, failure=None
    )
    assert not allows_draft(ungrounded)  # grounding None is not enough for RAG reasons
    failed = ungrounded.model_copy(update={"grounding": {"ok": False}})
    assert not allows_draft(failed)
    ok = ungrounded.model_copy(update={"grounding": {"ok": True}})
    assert not allows_draft(ok)  # bare success flag is not grounding evidence
    # Caller cannot opt out: the flag is False but grounding is still required.
    no_tools = decide_notice(
        PersonalNoticeInput(**dict(BASE, unresolved_legal_question=False)),
        ScriptedModel(candidate(excerpt="폐업")),
        budget=ExecutionBudget(),
    )
    assert no_tools.plan["decision"] == "HOLD" and not allows_draft(no_tools)


def test_missing_input_is_a_host_error():
    graph = host_graph(ScriptedModel(candidate()))
    with pytest.raises(ValueError):
        graph.invoke({"case_id": "c"}, {"configurable": {"thread_id": "t3"}})


@pytest.mark.parametrize("reason", [None, "unknown", "deadline_reminder_due"])
def test_notice_gate_rejects_unknown_action(reason):
    assert not allows_draft({"plan": {"decision": "ACTION", "reason": reason}, "failure": None})


def test_malformed_draft_reason_fails_closed():
    for reason in ([], {}, 123):
        assert not allows_draft({"plan": {"decision": "ACTION", "reason": reason}, "failure": None})


def test_loan_draft_reason_and_artifact_must_match():
    from app.agents.personal_entry import LOAN_DRAFT_KINDS, STATE_UPDATE_REASONS, allows_loan_draft

    for reason, kind in LOAN_DRAFT_KINDS.items():
        plan = {"decision": "ACTION", "reason": reason, "artifact_kind": kind}
        assert allows_loan_draft(plan)
        assert not allows_loan_draft(dict(plan, artifact_kind="unknown"))
        assert not allows_loan_draft(dict(plan, decision="HOLD"))
    for reason in STATE_UPDATE_REASONS:
        assert not allows_loan_draft({"decision": "ACTION", "reason": reason})


@pytest.mark.parametrize("remaining", [0, 32])
def test_s01_verified_sessions_control_grounded_action(remaining):
    model = ScriptedModel(candidate(excerpt="폐업"))
    result = decide_notice(
        PersonalNoticeInput(**dict(BASE, remaining_sessions=remaining)),
        model,
        budget=ExecutionBudget(),
        **synthetic_grounding(),
    )
    if remaining == 0:
        assert result.plan["decision"] == "SILENT" and model.calls == 0
        assert not allows_draft(result)
    else:
        assert result.plan["reason"] == "closure_with_remaining"
        assert allows_draft(result)


def test_s01_existing_citation_id_with_wrong_claim_blocks_draft():
    result = decide_notice(
        PersonalNoticeInput(**BASE),
        ScriptedModel(candidate(excerpt="폐업")),
        budget=ExecutionBudget(),
        search=lambda q: CLOSURE,
        citation_selector=lambda items: [
            CLOSURE_CITES[0],
            ("s-terms-10", "영업을 종료하는 경우", "refund_basis"),
        ],
    )
    assert result.plan["decision"] == "HOLD"
    assert not allows_draft(result)


@pytest.mark.parametrize(
    "goal, recommendation",
    [("continue_using", "continuation_terms"), ("want_to_end", "refund_review")],
)
def test_s05_grounded_goal_pair(goal, recommendation):
    result = decide_notice(
        PersonalNoticeInput(**dict(BASE, text="이용권 승계 안내", goal=goal, goal_confirmed=True)),
        ScriptedModel(candidate(category="succession", excerpt="승계")),
        budget=ExecutionBudget(),
        **synthetic_grounding(),
    )
    assert result.plan["reason"] == "succession_notice"
    assert result.plan["recommendation"] == recommendation
    assert allows_draft(result)


@pytest.mark.parametrize("impact, decision", [(True, "ACTION"), (False, "SILENT"), (None, "HOLD")])
def test_s09_grounded_impact_pair(impact, decision):
    result = decide_notice(
        PersonalNoticeInput(**dict(BASE, text="휴업 안내", verified_impact=impact)),
        ScriptedModel(candidate(category="temporary_closure", excerpt="휴업")),
        budget=ExecutionBudget(),
        **synthetic_grounding(),
    )
    assert result.plan["decision"] == decision
    assert allows_draft(result) is (decision == "ACTION")


@pytest.mark.parametrize(
    "field, value", [("remaining_sessions", True), ("verified_impact", "true")]
)
def test_host_verified_facts_are_not_coerced(field, value):
    with pytest.raises(ValidationError):
        PersonalNoticeInput(**dict(BASE, **{field: value}))


def test_unconfirmed_goal_does_not_change_recommendation():
    result = decide_notice(
        PersonalNoticeInput(**dict(BASE, text="이용권 승계 안내", goal="want_to_end")),
        ScriptedModel(candidate(category="succession", excerpt="승계")),
        budget=ExecutionBudget(),
        **synthetic_grounding(),
    )
    assert result.plan["recommendation"] is None


def test_grounding_gate_rejects_missing_claim_and_mismatched_citation():
    result = decide_notice(
        PersonalNoticeInput(**BASE),
        ScriptedModel(candidate(excerpt="폐업")),
        budget=ExecutionBudget(),
        **synthetic_grounding(),
    )
    assert allows_draft(result)
    assert not allows_draft(result.model_copy(update={"citations": []}))
    incomplete = dict(result.grounding, supported=[])
    assert not allows_draft(result.model_copy(update={"grounding": incomplete}))
