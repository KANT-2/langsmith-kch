"""기획안 v1.3 신규 스키마 (개인 선호 · 이벤트 봉투 · 차용) 계약 테스트.

예제 JSON은 가상 데이터다 (tests/fixtures/loan_user_a.json, profile_user_a.json).
데이터·도메인 fixture(차용 v1 · 부분 상환 · 충돌 · 기한 replay)가 오면 그것으로 바꾼다.
"""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.schemas import (
    EXPORTED_MODELS,
    AgreementKind,
    ArtifactKind,
    Case,
    ConfirmationState,
    CounterpartyResponse,
    Decision,
    DraftStatus,
    EventEnvelope,
    LoanAgreement,
    LoanArtifact,
    LoanCase,
    LoanReasonCode,
    Pass,
    PersonalProfile,
    Preference,
    ReasonCode,
    Repayment,
    RepaymentStatus,
)
from app.schemas.export import build
from app.schemas.reasons import case_reason

FIX = Path(__file__).parent / "fixtures"
AT = "2026-12-16T09:00:00+09:00"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def ref(kind: str = "loan", ref_id: str = "loan-a-b", owner: str = "user-a") -> dict:
    return {"kind": kind, "ref_id": ref_id, "owner_id": owner}


# ── 기존 계약 보존 ─────────────────────────────────────────────


def test_existing_models_are_still_exported_unchanged_names():
    names = [m.__name__ for m in EXPORTED_MODELS]
    assert names[:10] == [
        "Pass",
        "Notice",
        "NoticeClassification",
        "Case",
        "Draft",
        "Record",
        "OutboxItem",
        "ProgressEvent",
        "RequestWriterInput",
        "RequestWriterOutput",
    ]
    assert "loan" not in Pass.model_fields  # Pass에 차용을 섞지 않음


# PR #20(Personal 판단)이 내는 이유 중 공용 enum에 새로 넣기로 한 13개 (PM 합의 12/17)
PERSONAL_NOTICE = {
    "all_routes_resolved", "no_impact", "no_new_facts", "unrelated_event",
    "agreement_unconfirmed", "event_order_uncertain", "execution_failed", "impact_unknown",
    "suspension_affects_agreement", "succession_notice",
    "semantic_duplicate", "evidence_conflict",  # 리뷰 009: 공통 precheck가 공지에도 냄
}  # fmt: skip
PERSONAL_LOAN = {
    "deadline_passed", "inactive_agreement", "no_new_facts", "unrelated_event",
    "agreement_unconfirmed", "event_order_uncertain", "execution_failed", "impact_unknown",
    "payment_check_required",
}  # fmt: skip


def test_personal_reasons_are_in_shared_enums():
    assert PERSONAL_NOTICE <= {c.value for c in ReasonCode}
    assert PERSONAL_LOAN <= {c.value for c in LoanReasonCode}
    assert len(PERSONAL_NOTICE | PERSONAL_LOAN) == 15
    # 공지 판정 경로 통합으로 빼기로 한 이유는 넣지 않는다
    assert "notice_action_required" not in {c.value for c in ReasonCode}


def test_loan_reasons_are_separate_from_pass_reasons():
    assert not {c.value for c in LoanReasonCode} & {"backlog_at_start", "other_branch"}
    with pytest.raises(ValidationError):
        LoanCase(
            case_id="lc",
            event_id="ev",
            loan_id="loan-a-b",
            decision=Decision.SILENT,
            reasons=[ReasonCode.OTHER_BRANCH],
            summary="x",
            created_at=AT,
        )


# ── 예제 JSON ────────────────────────────────────────────────


def test_loan_fixture_round_trips():
    loan = LoanAgreement.model_validate(load("loan_user_a.json"))
    confirmed = [r for r in loan.repayments if r.status is RepaymentStatus.CONFIRMED]
    assert loan.principal - sum(r.principal_applied for r in confirmed) == 700_000  # S12 예시
    assert LoanAgreement.model_validate_json(loan.model_dump_json()) == loan


def test_profile_fixture_round_trips():
    p = PersonalProfile.model_validate(load("profile_user_a.json"))
    assert {x.ref.kind for x in p.preferences} == {"pass", "loan"}
    assert PersonalProfile.model_validate_json(p.model_dump_json()) == p


@pytest.mark.parametrize(
    ("name", "fixture"),
    [("LoanAgreement", "loan_user_a.json"), ("PersonalProfile", "profile_user_a.json")],
)
def test_exported_schema_accepts_fixture_and_rejects_typo(name, fixture):
    v = Draft202012Validator(build()[name])
    data = load(fixture)
    assert list(v.iter_errors(data)) == []
    assert list(v.iter_errors({**data, "typo": 1}))


# ── 개인 선호 ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "bad",
    [
        {"ref": ref("pass", "pass-a"), "goal": "deadline_matters"},  # 이용권에 차용 목표
        {"ref": ref(), "goal": "continue_using"},  # 차용에 이용권 목표
        {"ref": ref(), "reminder_enabled": True},  # 켰는데 시점 없음
        {"ref": ref(), "reminder_enabled": False, "reminder_days": 3},  # 껐는데 시점 있음
        {"ref": ref(), "reminder_days": 3},  # 미설정인데 시점 있음
        {"ref": ref(), "reminder_enabled": True, "reminder_days": 7},  # 0 · 3만
    ],
)
def test_bad_preferences_are_rejected(bad):
    with pytest.raises(ValidationError):
        Preference.model_validate({"version": 1, "updated_at": AT, **bad})


def test_unset_preference_is_all_none_not_guessed():
    p = Preference.model_validate({"ref": ref(), "version": 1, "updated_at": AT})
    assert (p.goal, p.reminder_enabled, p.tone, p.confirmed_at) == (None, None, None, None)


def test_profile_rejects_other_owner_and_duplicate_refs():
    data = load("profile_user_a.json")
    data["preferences"][1]["ref"]["owner_id"] = "user-b"
    with pytest.raises(ValidationError, match="다른 사용자"):
        PersonalProfile.model_validate(data)
    data = load("profile_user_a.json")
    data["preferences"].append({**data["preferences"][1], "version": 2})
    with pytest.raises(ValidationError, match="두 번"):
        PersonalProfile.model_validate(data)


def test_naive_datetime_is_rejected():
    with pytest.raises(ValidationError):
        Preference.model_validate({"ref": ref(), "version": 1, "updated_at": "2026-12-16T09:00"})


# ── 이벤트 봉투 ──────────────────────────────────────────────


def envelope(**kw) -> dict:
    return {
        "event_id": "ev-1",
        "owner_id": "user-a",
        "ref": ref(),
        "kind": "deadline",
        "source_kind": "replay",
        "source_ref": "tick-2027-01-22",
        "payload_hash": "h",
        "occurred_at": AT,
        "received_at": AT,
        "as_of": "2027-01-22T09:00:00+09:00",
        "sequence": 1,
        "replay_id": "S14-A",
        **kw,
    }


def test_deadline_replay_envelope_is_valid():
    e = EventEnvelope.model_validate(envelope())
    assert e.as_of.year == 2027


@pytest.mark.parametrize(
    "kw",
    [
        {"owner_id": "user-b"},  # 약속 owner와 다름
        {"kind": "notice"},  # 공지는 이용권에만
        {"ref": ref("pass", "pass-a"), "kind": "deadline"},  # 이용권에 차용 이벤트
        {"replay_id": None},  # 재생인데 replay_id 없음
        {"source_kind": "manual"},  # 재생이 아닌데 replay_id 있음
        {"sequence": 0},
    ],
)
def test_bad_envelopes_are_rejected(kw):
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(envelope(**kw))


def test_notice_envelope_points_to_existing_notice():
    e = EventEnvelope.model_validate(
        envelope(
            ref=ref("pass", "pass-a"),
            kind="notice",
            source_kind="manual",
            source_ref="notice-closure",
            replay_id=None,
        )
    )
    assert e.source_ref == "notice-closure"


# ── 차용 ─────────────────────────────────────────────────────


def test_candidate_loan_may_have_unknowns_but_active_may_not():
    cand = LoanAgreement(
        loan_id="l", owner_id="user-a", role="lender", counterparty_ref="friend-b", terms_version=1
    )
    assert cand.principal is None and cand.interest.kind == "unknown"  # 임의 확정 0 (S10)
    assert cand.funded_status == "unknown"
    with pytest.raises(ValidationError, match="검토 대기"):
        LoanAgreement(
            loan_id="l",
            owner_id="user-a",
            role="lender",
            counterparty_ref="friend-b",
            terms_version=1,
            status="active",
            principal=1_000_000,
        )


@pytest.mark.parametrize(
    "interest",
    [
        {"kind": "none_explicit"},  # 무이자 근거 없음
        {"kind": "agreed", "basis_ref": "m"},  # 약정인데 이율 없음
        {"kind": "unknown", "annual_rate_pct": 5},  # 미확인인데 이율
        {"kind": "agreed", "basis_ref": "m", "annual_rate_pct": 25},  # 상한 초과
    ],
)
def test_bad_interest_terms_are_rejected(interest):
    data = load("loan_user_a.json")
    data["interest"] = interest
    with pytest.raises(ValidationError):
        LoanAgreement.model_validate(data)


@pytest.mark.parametrize(
    "bad",
    [
        {"amount": 0},
        {"principal_applied": 300000},  # 한쪽만 배분
        {"principal_applied": 200000, "interest_applied": 0},  # 합이 다름
        {"status": "confirmed"},  # 증빙 없이 확인
    ],
)
def test_bad_repayments_are_rejected(bad):
    with pytest.raises(ValidationError):
        Repayment.model_validate({"repayment_id": "r", "amount": 300000, "on": "2026-12-10", **bad})


def test_loan_rejects_duplicate_repayment_ids_and_version_zero():
    data = load("loan_user_a.json")
    data["repayments"].append(data["repayments"][0])
    with pytest.raises(ValidationError, match="같은 상환 ID"):
        LoanAgreement.model_validate(data)
    data = load("loan_user_a.json")
    data["repayment_version"] = 0
    with pytest.raises(ValidationError):
        LoanAgreement.model_validate(data)


def test_loan_case_hold_needs_checklist_and_only_action_has_artifacts():
    base = {"case_id": "lc", "event_id": "ev", "loan_id": "l", "summary": "x", "created_at": AT}
    with pytest.raises(ValidationError, match="checklist"):
        LoanCase.model_validate({**base, "decision": "HOLD", "reasons": ["interest_unknown"]})
    with pytest.raises(ValidationError, match="ACTION"):
        LoanCase.model_validate(
            {**base, "decision": "SILENT", "reasons": ["reminder_off"], "artifact_ids": ["a"]}
        )


def artifact(kind: ArtifactKind, **kw) -> dict:
    snap = {
        "terms_version": 1,
        "repayment_version": 1,
        "latest_event_sequence": 3,
        "artifact_hash": "h",
        "recipient_ref": None if kind in ("loan_doc", "amendment") else "friend-b",
    }
    return {
        "artifact_id": "art",
        "case_id": "lc",
        "loan_id": "loan-a-b",
        "kind": kind,
        "title": "t",
        "body": "b",
        "version": 1,
        "snapshot": snap,
        "confirmation": "none" if kind in ("loan_doc", "amendment") else None,
        "created_at": AT,
        **kw,
    }


def test_document_and_message_artifacts_are_valid():
    doc = LoanArtifact.model_validate(artifact(ArtifactKind.AMENDMENT))
    msg = LoanArtifact.model_validate(artifact(ArtifactKind.REMINDER))
    assert doc.confirmation is ConfirmationState.NONE and msg.confirmation is None
    assert msg.status is DraftStatus.PENDING_APPROVAL


@pytest.mark.parametrize(
    ("kind", "kw"),
    [
        ("loan_doc", {"confirmation": None}),  # 문서인데 확인 상태 없음
        ("reminder", {"confirmation": "none"}),  # 메시지에 양측 확인
        ("loan_doc", {"status": "mock_sent"}),  # 문서 확인으로 자동 발송 금지
    ],
)
def test_confirmation_and_send_approval_are_separate(kind, kw):
    with pytest.raises(ValidationError):
        LoanArtifact.model_validate(artifact(kind, **kw))


def test_message_without_recipient_is_rejected():
    data = artifact(ArtifactKind.REPLY)
    data["snapshot"]["recipient_ref"] = None
    with pytest.raises(ValidationError, match="recipient_ref"):
        LoanArtifact.model_validate(data)


@pytest.mark.parametrize(
    ("choice", "due", "ok"),
    [
        ("reschedule", "2027-02-25", True),
        ("reschedule", None, False),
        ("planned", None, True),
        ("paid_claim", "2027-02-25", False),
    ],
)
def test_counterparty_response_date_only_for_reschedule(choice, due, ok):
    data = {"response_id": "r", "outbox_id": "o", "choice": choice, "at": AT}
    data["proposed_due_on"] = due
    if ok:
        CounterpartyResponse.model_validate(data)
    else:
        with pytest.raises(ValidationError):
            CounterpartyResponse.model_validate(data)


# --- 리뷰 005: completed 최소 조건 ---

LOAN = load("loan_user_a.json")


def _paid(rid: str, amount: int, status: str = "confirmed", **kw) -> dict:
    return {
        "repayment_id": rid,
        "amount": amount,
        "on": "2027-01-20",
        "status": status,
        "evidence_ref": None if status == "pending" else f"ev-{rid}",
        **kw,
    }


def test_r005_completed_without_repayments_is_rejected():
    """리뷰 반례: 상환 기록 없이 completed."""
    bad = {**LOAN, "status": "completed", "repayments": [], "repayment_version": 0}
    with pytest.raises(ValidationError, match="원금보다 적으면"):
        LoanAgreement.model_validate(bad)


def test_r005_completed_with_partial_repayment_is_rejected():
    with pytest.raises(ValidationError, match="원금보다 적으면"):
        LoanAgreement.model_validate({**LOAN, "status": "completed"})  # 30만 / 100만


def test_r005_completed_with_pending_repayment_is_rejected():
    reps = [_paid("r1", 1_000_000), _paid("r2", 10_000, status="pending")]
    with pytest.raises(ValidationError, match="증빙 확인 전"):
        LoanAgreement.model_validate(
            {**LOAN, "status": "completed", "repayments": reps, "repayment_version": 2}
        )


def test_r005_interest_portion_does_not_count_toward_principal():
    reps = [_paid("r1", 1_000_000, principal_applied=990_000, interest_applied=10_000)]
    with pytest.raises(ValidationError, match="원금보다 적으면"):
        LoanAgreement.model_validate(
            {**LOAN, "status": "completed", "repayments": reps, "repayment_version": 1}
        )


def test_r005_reversed_repayment_does_not_count():
    reps = [_paid("r1", 1_000_000, status="reversed")]
    with pytest.raises(ValidationError, match="원금보다 적으면"):
        LoanAgreement.model_validate(
            {**LOAN, "status": "completed", "repayments": reps, "repayment_version": 1}
        )


def test_r005_fully_repaid_with_evidence_can_be_completed():
    reps = [_paid("r1", 300_000), _paid("r2", 700_000)]
    loan = LoanAgreement.model_validate(
        {**LOAN, "status": "completed", "repayments": reps, "repayment_version": 2}
    )
    assert loan.confirmed_principal_paid() == 1_000_000


# --- 리뷰 005 라운드 2: 이자 미확인 + 배분 없음 ---

UNKNOWN_INTEREST = {"kind": "unknown"}
AGREED = {"kind": "agreed", "basis_ref": "chat-a-b#m9", "annual_rate_pct": 5}


@pytest.mark.parametrize("interest", [UNKNOWN_INTEREST, AGREED])
def test_r005_r2_unallocated_payment_cannot_complete_without_explicit_no_interest(interest):
    """리뷰 반례: 이자 모름 + 배분 없음 + 입금 100만 → 완료되면 안 된다."""
    bad = {
        **LOAN,
        "interest": interest,
        "status": "completed",
        "repayment_version": 1,
        "repayments": [_paid("r", 1_000_000)],
    }
    with pytest.raises(ValidationError, match="배분 확인 전"):
        LoanAgreement.model_validate(bad)
    active = LoanAgreement.model_validate({**bad, "status": "active"})
    assert active.confirmed_principal_paid() == 0  # 배분 전에는 원금 상환으로 안 셈


def test_r005_r2_allocated_payment_can_complete_with_unknown_interest():
    reps = [_paid("r", 1_000_000, principal_applied=1_000_000, interest_applied=0)]
    loan = LoanAgreement.model_validate(
        {
            **LOAN,
            "interest": UNKNOWN_INTEREST,
            "status": "completed",
            "repayments": reps,
            "repayment_version": 1,
        }
    )
    assert loan.confirmed_principal_paid() == 1_000_000


def test_r005_r2_explicit_no_interest_counts_unallocated_as_principal():
    loan = LoanAgreement.model_validate(
        {
            **LOAN,
            "status": "completed",
            "repayments": [_paid("r", 1_000_000)],
            "repayment_version": 1,
        }
    )
    assert loan.interest.kind == "none_explicit" and loan.confirmed_principal_paid() == 1_000_000


# ── Personal 결과 → Case 이유 (리뷰 009, PM 합의 12/17) ─────────────────
# PR #20 head 032d69b personal_policy.precheck가 낼 수 있는 (판정, 이유) 전부
PRECHECK = [
    ("HOLD", "agreement_unconfirmed"),
    ("SILENT", "duplicate_event"),
    ("SILENT", "semantic_duplicate"),
    ("HOLD", "event_order_uncertain"),
    ("SILENT", "newer_event_exists"),
    ("HOLD", "evidence_conflict"),
    ("ACTION", "correction_received"),
    ("SILENT", "unrelated_event"),
    ("SILENT", "all_routes_resolved"),
    ("SILENT", "no_new_facts"),
    ("HOLD", "impact_unknown"),
]
# personal_notice.precheck_notice · evaluate_notice_candidate가 더 낼 수 있는 것
NOTICE_ONLY = [
    ("HOLD", "missing_notice_source"),
    ("HOLD", "missing_contract_info"),
    ("SILENT", "no_remaining_sessions"),
    ("ACTION", "suspension_affects_agreement"),
    ("SILENT", "short_suspension_no_impact"),
    ("ACTION", "closure_with_remaining"),
    ("ACTION", "succession_notice"),
    ("SILENT", "not_relevant"),
]


@pytest.mark.parametrize(("decision", "reason"), PRECHECK + NOTICE_ONLY)
def test_every_personal_notice_reason_becomes_a_valid_case(decision, reason):
    """공지 경로의 모든 반환이 Decision·ReasonCode 검증과 API 직렬화를 통과한다."""
    code = case_reason(AgreementKind.PASS, reason)
    case = Case(
        case_id="c",
        pass_id="p",
        notice_id="n",
        decision=Decision(decision),
        reasons=[code],
        summary="x",
        checklist=["확인"] if decision == "HOLD" else [],
        created_at=AT,
    )
    assert Case.model_validate_json(case.model_dump_json()) == case
    assert code.value == {"duplicate_event": "duplicate_notice"}.get(
        reason, {"newer_event_exists": "newer_notice_exists"}.get(reason, reason)
    )


# all_routes_resolved는 공지 전용으로 합의됨 (LoanReasonCode에 없음).
# 차용 facts에서 나오면 거부 (PM 확정 12/17 16:27, #20에서 차용 경로 수정)
LOAN_PRECHECK = [x for x in PRECHECK if x[1] != "all_routes_resolved"]


@pytest.mark.parametrize(("decision", "reason"), LOAN_PRECHECK)
def test_every_personal_loan_precheck_reason_becomes_a_valid_loan_case(decision, reason):
    code = case_reason(AgreementKind.LOAN, reason)
    assert code.value == reason  # 차용은 이름을 바꾸지 않음
    case = LoanCase(
        case_id="lc",
        event_id="ev",
        loan_id="loan-a-b",
        decision=Decision(decision),
        reasons=[code],
        summary="x",
        checklist=["확인"] if decision == "HOLD" else [],
        created_at=AT,
    )
    assert LoanCase.model_validate_json(case.model_dump_json()) == case


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (AgreementKind.PASS, "notice_action_required"),  # 빼기로 한 이유
        (AgreementKind.PASS, "deadline_passed"),  # 차용 전용
        (AgreementKind.LOAN, "duplicate_notice"),  # 공지 전용
        (AgreementKind.LOAN, "all_routes_resolved"),  # 공지 전용 (PM 확정)
        (AgreementKind.LOAN, "made_up"),
    ],
)
def test_unregistered_reason_is_not_converted(kind, reason):
    with pytest.raises(ValueError, match="등록되지 않은 이유"):
        case_reason(kind, reason)
