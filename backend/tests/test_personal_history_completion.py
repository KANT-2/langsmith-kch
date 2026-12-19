"""S02/S08/S13/S15 exercise read-only decisions with synthetic verified records."""

from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace as NS

import pytest

from app.agents.personal_completion import completion_plan
from app.agents.personal_history import VerifiedEvent, evaluate_history_graph

EVENT = VerifiedEvent(
    "a",
    "pass-a",
    "notice",
    1,
    None,
    "e1",
    "hash1",
    "2026-12-16T10:00:00+09:00",
    {"status": "closure"},
)
FACTS = {"owner_id": "a", "agreement_id": "pass-a", "kind": "notice", "verified_impact": True}


def decide(event, history=(), routes=None, **changes):
    return evaluate_history_graph(
        {
            **FACTS,
            **changes,
            "owner_id": event.owner_id,
            "agreement_id": event.agreement_id,
            "kind": event.kind,
        },
        event,
        history,
        authorized_owner_id="a",
        route_context=routes,
    )


def test_s02_exact_and_semantic_replay():
    for event, reason in [
        (replace(EVENT, event_id="e2"), "duplicate_event"),
        (replace(EVENT, event_id="e2", payload_hash="hash2"), "semantic_duplicate"),
    ]:
        assert decide(event, [EVENT])["plan"]["reason"] == reason


def test_s15_scope_and_order():
    prior = replace(
        EVENT, event_id="e2", payload_hash="hash2", verified_facts={"status": "succession"}
    )
    assert decide(prior, [EVENT])["plan"]["reason"] == "event_order_uncertain"
    assert (
        decide(replace(prior, occurred_at="2026-12-15T10:00:00+09:00"), [EVENT])["plan"]["reason"]
        == "newer_event_exists"
    )
    for event in [
        replace(EVENT, agreement_id="other"),
        replace(EVENT, replay_id="demo"),
        replace(EVENT, terms_version=2),
    ]:
        assert decide(event, [EVENT])["plan"]["reason"] == "citation_not_verified"
    with pytest.raises(PermissionError):
        decide(replace(EVENT, owner_id="b"), [EVENT])


def test_s08_remaining_route_and_new_facts():
    common = {"known_routes": ["business", "card_company"], "resolved_routes": ["card_company"]}
    silent = decide(EVENT, routes={**common, "changed_routes": []})
    assert silent["plan"]["reason"] == "no_new_facts"
    resolved_change = decide(EVENT, routes={**common, "changed_routes": ["card_company"]})
    assert resolved_change["plan"]["decision"] == "SILENT"
    action = decide(EVENT, routes={**common, "changed_routes": ["business"]})
    assert action["plan"]["reason"] == "citation_not_verified"
    assert action["affected_routes"] == ("business",)
    all_done = decide(
        EVENT, routes={**common, "resolved_routes": common["known_routes"], "changed_routes": []}
    )
    assert all_done["plan"]["reason"] == "all_routes_resolved"


def test_correction_precedes_duplicate_and_never_writes():
    corrected = replace(
        EVENT,
        event_id="correction",
        payload_hash="corrected",
        occurred_at="2026-12-16T11:00:00+09:00",
    )
    plan = decide(corrected, [EVENT], correction_verified=True)["plan"]
    assert plan["invalidate_previous"] and plan["decision"] == "ACTION"
    replay = decide(corrected, [EVENT, corrected], correction_verified=True)["plan"]
    assert replay["decision"] == "SILENT" and not replay["invalidate_previous"]


def repayment(id, amount, status="confirmed", source=None):
    return NS(
        repayment_id=id,
        amount=amount,
        principal_applied=amount,
        interest_applied=0,
        evidence_ref=source or id,
        status=status,
    )


def loan(*rows):
    return NS(
        owner_id="a",
        loan_id="loan",
        status="active",
        principal=1000000,
        due_on=date(2027, 1, 25),
        funded_status="confirmed",
        repayment_version=2,
        interest=NS(kind="none_explicit", basis_ref="signed"),
        repayments=list(rows),
    )


def confirm(role, version=2, target_hash="snapshot", choice="confirm"):
    return NS(
        loan_id="loan",
        target_kind="repayment",
        target_id="loan",
        target_version=version,
        target_hash=target_hash,
        actor_role=role,
        choice=choice,
        confirmed_at=datetime.now(UTC),
    )


def check(agreement, confirmations=(), **kwargs):
    return completion_plan(
        agreement,
        confirmations,
        authorized_owner_id="a",
        target_hash="snapshot",
        verified_interest_balance=0,
        **kwargs,
    )


def test_s13_completion_requires_both_current_confirmations():
    agreement = loan(repayment("r1", 300000), repayment("r2", 700000))
    owner = confirm("owner")
    assert check(agreement, [owner, confirm("counterparty")]).eligible
    for other in [
        [],
        [confirm("counterparty", version=1)],
        [confirm("counterparty", target_hash="stale")],
        [confirm("counterparty", choice="decline")],
    ]:
        assert not check(agreement, [owner, *other]).eligible
    assert agreement.status == "active"  # a plan cannot change storage


def test_s13_partial_reversed_and_duplicate_evidence():
    agreement = loan(repayment("r1", 300000), repayment("r2", 400000))
    assert check(agreement).balance == 300000
    reversed_loan = loan(repayment("r1", 300000), repayment("r2", 700000, "reversed"))
    plan = check(reversed_loan, previously_completed=True)
    assert plan.invalidate_completion and plan.balance == 700000
    duplicate = loan(repayment("r1", 300000, source="same"), repayment("r2", 700000, source="same"))
    assert check(duplicate).reason == "evidence_conflict"
    pending = loan(repayment("r1", 300000), repayment("r2", 700000, "pending"))
    assert check(pending).reason == "paid_claim_unverified"


def test_reused_event_identity_and_invalid_interest_value():
    with pytest.raises(ValueError):
        decide(replace(EVENT, payload_hash="changed"), [EVENT])
    agreement = loan(repayment("r1", 1000000))
    assert (
        completion_plan(
            agreement,
            [],
            authorized_owner_id="a",
            target_hash="snapshot",
            verified_interest_balance=False,
        ).reason
        == "evidence_conflict"
    )


def test_notice_history_precheck_skips_model_and_filters_routes():
    from test_personal_checklist import ScriptedModel

    from app.agents.personal_budget import ExecutionBudget
    from app.agents.personal_history import evaluate_notice_history_graph
    from scripts.personal_eval_common import synthetic_grounding

    model = ScriptedModel(
        {"category": "temporary_closure", "rationale": "fixture", "evidence_excerpt": "휴업"}
    )
    verified = {
        "owner_id": "a",
        "agreement_id": "pass-a",
        "verified_related": True,
        "verified_impact": True,
        "remaining_sessions": 32,
        "verified_source": True,
    }
    result = evaluate_notice_history_graph(
        model,
        "휴업 안내",
        verified,
        EVENT,
        [EVENT],
        authorized_owner_id="a",
    )
    assert result["plan"]["decision"] == "SILENT" and model.calls == 0
    updated = replace(
        EVENT,
        event_id="e2",
        payload_hash="hash2",
        occurred_at="2026-12-16T11:00:00+09:00",
        verified_facts={"status": "temporary_closure"},
    )
    result = evaluate_notice_history_graph(
        model,
        "휴업 안내",
        verified,
        updated,
        [EVENT],
        authorized_owner_id="a",
        route_context={
            "known_routes": ["business", "card_company"],
            "resolved_routes": ["card_company"],
            "changed_routes": ["business"],
        },
        budget=ExecutionBudget(),
        as_of="2026-12-21",
        agreement_type="prepaid_pass",
        **synthetic_grounding(),
    )
    assert result["plan"]["reason"] == "suspension_affects_agreement", result["grounding"]
    assert result["affected_routes"] == ("business",) and model.calls == 1


def test_unapproved_reason_cannot_be_written_to_shared_enum():
    from enum import StrEnum

    from app.agents.personal_reason import ReasonContractPending, resolve_shared_reason

    class SharedReason(StrEnum):
        DUPLICATE = "duplicate_notice"

    assert resolve_shared_reason("duplicate_notice", SharedReason) is SharedReason.DUPLICATE
    with pytest.raises(ReasonContractPending):
        resolve_shared_reason("duplicate_event", SharedReason)
    assert (
        resolve_shared_reason(
            "duplicate_event",
            SharedReason,
            approved_aliases={"duplicate_event": "duplicate_notice"},
        )
        is SharedReason.DUPLICATE
    )
