"""Cross-module safety, budget, retrieval and version regression."""

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest
from personal_corpus import CLOSURE, CLOSURE_CITES
from test_personal_history_completion import confirm, loan, repayment
from test_personal_policy import BASE

from app.agents.personal_approval import ApprovalSnapshot, approval_current
from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_graph import build_notice_graph, evaluate_repayment_graph
from app.agents.personal_history import VerifiedEvent, evaluate_history_graph
from app.agents.personal_policy import evaluate
from app.agents.personal_retrieval import Evidence, verify_citations


@pytest.mark.parametrize("value", [False, None, 0, -1, "1000", 1.5])
def test_invalid_principal_cannot_act(value):
    assert evaluate(dict(BASE, principal=value)).decision == "HOLD"


@pytest.mark.parametrize("field", ["exact_duplicate", "correction_verified", "repayment_verified"])
def test_nonboolean_fact_rejected(field):
    with pytest.raises(ValueError):
        evaluate(dict(BASE, **{field: "false"}))


def test_profile_conflict_and_invalid_version():
    assert evaluate(dict(BASE, preference=dict(BASE["preference"], conflict=True))).reason == (
        "reminder_off"
    )
    assert evaluate(dict(BASE, terms_version=None)).decision == "HOLD"
    assert evaluate(dict(BASE, as_of="invalid")).decision == "HOLD"


def test_approval_all_versions_and_owner():
    approval = ApprovalSnapshot("a", "loan", 1, 1, 1, "snapshot")
    assert approval_current(approval, approval, owner_id="a")
    for field in ("terms_version", "preference_version", "repayment_version"):
        assert not approval_current(approval, replace(approval, **{field: 2}), owner_id="a")
    assert not approval_current(approval, replace(approval, artifact_hash="new"), owner_id="a")
    with pytest.raises(PermissionError):
        approval_current(approval, approval, owner_id="b")


def test_budget_cannot_refund_twice():
    budget = ExecutionBudget(max_tokens=10)
    reservation = budget.reserve(8)
    budget.settle(reservation, 4)
    with pytest.raises(ValueError):
        budget.settle(reservation, 0)
    assert budget.tokens == 4


def test_notice_missing_impact_holds():
    assert evaluate(dict(BASE, kind="notice")).decision == "HOLD"


def test_older_semantic_correction_never_acts():
    a = VerifiedEvent(
        "a",
        "loan",
        "notice",
        1,
        None,
        "e1",
        "h1",
        "2026-12-16T10:00:00+09:00",
        {"status": "closure"},
    )
    older = replace(a, event_id="e2", payload_hash="h2", occurred_at="2026-12-15T10:00:00+09:00")
    result = evaluate_history_graph(
        dict(owner_id="a", agreement_id="loan", kind="notice", correction_verified=True),
        older,
        [a],
        authorized_owner_id="a",
    )
    assert result["plan"]["decision"] == "SILENT"


def test_repayment_history_and_completed_snapshot():
    a = VerifiedEvent(
        "a",
        "loan",
        "repayment",
        1,
        None,
        "e1",
        "h1",
        "2026-12-16T10:00:00+09:00",
        {"status": "confirmed"},
    )
    agreement = loan(repayment("r1", 1000000))
    agreement.terms_version = 1
    ctx = dict(authorized_owner_id="a", target_hash="snapshot", verified_interest_balance=0)
    confirmations = [confirm("owner"), confirm("counterparty")]
    assert evaluate_repayment_graph(a, agreement, confirmations, [], **ctx)["reason"] == (
        "fully_repaid"
    )
    assert evaluate_repayment_graph(a, agreement, confirmations, [a], **ctx)["reason"] == (
        "duplicate_event"
    )
    with pytest.raises(ValueError):
        evaluate_repayment_graph(replace(a, terms_version=2), agreement, confirmations, [], **ctx)


class BoundedModel:
    def get_num_tokens_from_messages(self, messages):
        return 100

    def with_structured_output(self, schema, **kwargs):
        return self

    def model_copy(self, *, update):
        for key, value in update.items():
            setattr(self, key, value)
        return self

    def invoke(self, messages, **kwargs):
        return {
            "parsed": {"category": "closure", "evidence_excerpt": "폐업", "rationale": "공지"},
            "raw": SimpleNamespace(usage_metadata={"input_tokens": 120, "output_tokens": 20}),
        }


def test_retrieval_graph_budget_and_distinct_sources():
    verified = dict(
        owner_id="a",
        authorized_owner_id="a",
        agreement_id="pass",
        verified_related=True,
        verified_impact=True,
        remaining_sessions=2,
        verified_source=True,
    )
    state = dict(
        text="폐업 안내",
        verified=verified,
        unresolved_legal_question=True,
        as_of="2026-12-21",
        agreement_type="prepaid_pass",
    )
    evidence = [
        Evidence(str(i), f"근거 문장 {i}", f"doc-{i}", "v1", date(2026, 1, 1)) for i in range(3)
    ]
    budget = ExecutionBudget()
    graph = build_notice_graph(
        BoundedModel(),
        budget=budget,
        search=lambda q: CLOSURE,
        citation_selector=lambda items: CLOSURE_CITES,
    )
    result = graph.invoke(state)
    assert result["plan"]["decision"] == "ACTION", result.get("grounding")
    assert len(result["citations"]) == 2 and budget.calls == 3 and budget.tokens == 140
    as_of = date(2026, 12, 21)
    assert not verify_citations([("0", "근거")], evidence, minimum=3, as_of=as_of)
    assert not verify_citations([("0", "근거")], [evidence[0], evidence[0]], minimum=1, as_of=as_of)
    bad = build_notice_graph(
        BoundedModel(),
        budget=ExecutionBudget(),
        search=lambda q: evidence,
        citation_selector=lambda items: [("0", "없는 근거")],
    )
    assert bad.invoke(state)["plan"]["decision"] == "HOLD"
    denied = build_notice_graph(
        BoundedModel(),
        budget=ExecutionBudget(max_calls=1),
        search=lambda q: evidence,
        citation_selector=lambda items: [],
    )
    with pytest.raises(TimeoutError):
        denied.invoke(state)


def test_korean_status_synonyms_do_not_hide_amount_changes():
    from app.agents.personal_identity import semantic_key

    identity = dict(owner_id="a", agreement_id="p", kind="notice", terms_version=1)
    a = semantic_key(**identity, verified_facts={"status": "폐업", "remaining": 3})
    assert a == semantic_key(**identity, verified_facts={"status": "영업 종료", "remaining": 3})
    assert a != semantic_key(**identity, verified_facts={"status": "폐업", "remaining": 4})


def test_verified_payment_claim_without_balance_cannot_act():
    facts = dict(BASE, kind="repayment", repayment_verified=True)
    assert evaluate(facts).decision == "HOLD"
    assert evaluate(dict(facts, verified_balance=0)).reason == "waiting_other_confirmation"
    assert evaluate(dict(facts, verified_balance=700000)).reason == "partial_repayment"


@pytest.mark.parametrize("value", ["invalid", 123, "2026-12-17"])
def test_invalid_event_order_is_uncertain(value):
    from app.agents.personal_identity import event_order

    assert event_order(value, "2026-12-17T10:00:00+09:00") == "uncertain"


@pytest.mark.parametrize("version", [-1, True, "1"])
def test_invalid_semantic_version(version):
    from app.agents.personal_identity import semantic_key

    with pytest.raises(ValueError):
        semantic_key(
            owner_id="a",
            agreement_id="p",
            kind="notice",
            verified_facts={"status": "closure"},
            terms_version=version,
        )


def test_malformed_classifier_attempts_are_charged():
    from app.agents.personal_classifier import classify_with_retry

    class MalformedModel(BoundedModel):
        def invoke(self, messages, **kwargs):
            return {
                "parsed": None,
                "raw": SimpleNamespace(usage_metadata={"input_tokens": 120, "output_tokens": 20}),
            }

    usage = {}
    budget = ExecutionBudget()
    result = classify_with_retry("폐업 안내", MalformedModel(), usage=usage, budget=budget)
    assert result.category == "uncertain"
    assert usage == {
        "attempts": 2,
        "input_tokens": 240,
        "output_tokens": 40,
        "invalid_outputs": 2,
    }
    assert budget.calls == 2
    assert budget.tokens == 280


def test_budget_exact_limits_and_failed_reservations():
    budget = ExecutionBudget(max_calls=2, max_tokens=10)
    first = budget.reserve(6)
    with pytest.raises(TimeoutError):
        budget.reserve(5)
    assert (budget.calls, budget.tokens) == (1, 6)
    budget.settle(first, 4)
    second = budget.reserve(6)
    budget.settle(second, 6)
    assert (budget.calls, budget.tokens) == (2, 10)
    with pytest.raises(TimeoutError):
        budget.reserve(0)


def test_budget_expired_reservation_and_settlement(monkeypatch):
    from app.agents import personal_budget

    budget = ExecutionBudget(started=0, max_seconds=90)
    monkeypatch.setattr(personal_budget, "monotonic", lambda: 89.0)
    reservation = budget.reserve(10)
    monkeypatch.setattr(personal_budget, "monotonic", lambda: 90.0)
    with pytest.raises(TimeoutError):
        budget.settle(reservation, 5)
    assert (budget.calls, budget.tokens) == (1, 5)
    with pytest.raises(TimeoutError):
        budget.reserve(0)
    with pytest.raises(ValueError):
        budget.settle(reservation, 0)


@pytest.mark.parametrize("actual", [-1, 11, True, 1.5])
def test_invalid_settlement_preserves_reservation(actual):
    budget = ExecutionBudget(max_tokens=10)
    reservation = budget.reserve(10)
    with pytest.raises(ValueError):
        budget.settle(reservation, actual)
    assert budget.tokens == 10
    budget.settle(reservation, 5)
    assert budget.tokens == 5


def test_history_rejects_stale_terms_version():
    event = VerifiedEvent(
        "a",
        "loan",
        "repayment",
        1,
        None,
        "e1",
        "h1",
        "2026-12-16T10:00:00+09:00",
        {"status": "confirmed"},
    )
    facts = dict(owner_id="a", agreement_id="loan", kind="repayment", terms_version=2)
    with pytest.raises(ValueError, match="terms version"):
        evaluate_history_graph(facts, event, [], authorized_owner_id="a")


@pytest.mark.parametrize(
    "text",
    [
        "폐업하지 않습니다.",
        "폐업은 취소되었습니다.",
        "폐업이 확정되지 않았습니다.",
        "폐업 안내를 철회합니다. 폐업은 취소되었습니다.",
        "폐업 사실이 아닙니다.",
        "휴업 일정이 취소되었습니다.",
        "폐업 계획은 없습니다.",
        "폐업하는 일은 없습니다.",
        "폐업 공지를 정정합니다. 정상 운영합니다.",
        "폐업 소식은 루머입니다.",
    ],
)
def test_negated_closure_candidate_holds(text):
    from app.agents.personal_classifier import classify_message

    result = classify_message(text, BoundedModel(), budget=ExecutionBudget())
    assert result.category == "uncertain"


@pytest.mark.parametrize(
    "text",
    [
        "12월 31일 폐업으로 예약이 취소되었습니다.",
        "폐업으로 남은 수업이 없습니다.",
        "폐업으로 환불이 불가능합니다.",
        "폐업하게 되어 죄송합니다. 환불 일정은 미정입니다.",
        "폐업 이후 남은 수업이 없습니다.",
    ],
)
def test_closure_with_unrelated_negation_is_kept(text):
    """Negation of another noun (reservation, class) must not hide the closure."""
    from app.agents.personal_classifier import classify_message

    result = classify_message(text, BoundedModel(), budget=ExecutionBudget())
    assert result.category == "closure"


@pytest.mark.parametrize("retries", [-1, 2, True, 1.5])
def test_skill_retry_limit_cannot_be_bypassed(retries):
    from app.agents.personal_skill import run_skill_agent

    with pytest.raises(ValueError, match="retry limit"):
        run_skill_agent(None, BASE, "확인", retries=retries)
