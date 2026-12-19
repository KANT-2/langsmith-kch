"""S17 시제품 검증. 가상 사용자 A: S01 미사용 금액 192만 원, 업체 답변 12/18(금)."""

from datetime import date, datetime
from itertools import count

import pytest
from pydantic import ValidationError

from app.events.deadline import KST
from app.events.refund import check_refund_deadlines, evaluate_refund, resolve_due
from app.schemas import AgreementKind, AgreementRef, EventEnvelope, EventKind, SourceKind
from app.schemas.refund import (
    DueBasis,
    ReceiptStatus,
    RefundPromise,
    RefundReceipt,
    RefundStatus,
)

MSG = date(2026, 12, 18)  # 금요일


def promise(**kw):
    base = dict(
        refund_id="rf-1",
        owner_id="user_a",
        origin_case_id="case-s01",
        pass_id="pass_a",
        counterparty_ref="biz_a_pilates",
        request_confirmed=True,
        amount=1_920_000,
        due_on=date(2026, 12, 25),
        due_basis=DueBasis.RELATIVE_RESOLVED,
        terms_version=1,
        status=RefundStatus.ACTIVE,
    )
    return RefundPromise(**{**base, **kw})


def at(m, d):
    return datetime(2026 if m == 12 else 2027, m, d, 9, tzinfo=KST)


def facts(**kw):
    return {"owner_id": "user_a", "authorized_owner_id": "user_a", **kw}


# ── 날짜 해석 (여름: 표현 목록 확장 대상) ──
@pytest.mark.parametrize(
    "quote,expected,basis",
    [
        ("다음 주 금요일까지 환불해 드리겠습니다", date(2026, 12, 25), DueBasis.RELATIVE_RESOLVED),
        ("12월 25일까지 입금 예정입니다", date(2026, 12, 25), DueBasis.EXPLICIT_DATE),
        ("1월 8일로 변경되었습니다", date(2027, 1, 8), DueBasis.EXPLICIT_DATE),
        ("곧 처리해 드릴게요", None, DueBasis.UNRESOLVED),
        ("영업일 기준 7일 이내", None, DueBasis.UNRESOLVED),
    ],
)
def test_resolve_due(quote, expected, basis):
    assert resolve_due(quote, MSG) == (expected, basis)


# ── 스키마 경계 ──
def test_pass_still_notice_only():
    ref = AgreementRef(kind=AgreementKind.PASS, ref_id="pass_a", owner_id="user_a")
    with pytest.raises(ValidationError):
        EventEnvelope(
            event_id="e",
            owner_id="user_a",
            ref=ref,
            kind=EventKind.DEADLINE,
            source_kind=SourceKind.INTERNAL,
            source_ref="x",
            payload_hash="h",
            occurred_at=at(12, 26),
            received_at=at(12, 26),
            as_of=at(12, 26),
            sequence=1,
        )


def test_mock_send_alone_cannot_activate():
    with pytest.raises(ValidationError):
        promise(request_confirmed=False)


def test_partial_is_not_completed():
    r = RefundReceipt(
        receipt_id="r1",
        amount=900_000,
        on=date(2026, 12, 26),
        evidence_ref="transfer.png",
        evidence_hash="h1",
        status=ReceiptStatus.CONFIRMED,
    )
    with pytest.raises(ValidationError):
        promise(receipts=[r], receipt_version=1, status=RefundStatus.COMPLETED)
    p = promise(receipts=[r], receipt_version=1)
    assert p.remaining() == 1_020_000


def test_same_evidence_twice_rejected():
    r = dict(
        amount=900_000,
        on=date(2026, 12, 26),
        evidence_ref="t.png",
        evidence_hash="same",
        status=ReceiptStatus.CONFIRMED,
    )
    with pytest.raises(ValidationError):
        promise(
            receipts=[RefundReceipt(receipt_id="r1", **r), RefundReceipt(receipt_id="r2", **r)],
            receipt_version=2,
        )


def test_unknown_amount_cannot_complete():
    with pytest.raises(ValidationError):
        promise(amount=None, status=RefundStatus.COMPLETED)


# ── tick ──
def test_tick_on_day_after_due_once():
    seen, seq = set(), count(1)
    assert check_refund_deadlines([promise()], at(12, 25), seen, lambda: next(seq)) == []
    ev = check_refund_deadlines([promise()], at(12, 26), seen, lambda: next(seq))
    assert len(ev) == 1 and ev[0].ref.kind is AgreementKind.REFUND
    assert check_refund_deadlines([promise()], at(12, 27), seen, lambda: next(seq)) == []


def test_correction_makes_old_tick_dead_and_new_one_fires():
    seen, seq = set(), count(1)
    corrected = promise(due_on=date(2027, 1, 8), due_basis=DueBasis.EXPLICIT_DATE, terms_version=2)
    assert check_refund_deadlines([corrected], at(12, 26), seen, lambda: next(seq)) == []
    assert len(check_refund_deadlines([corrected], at(1, 9), seen, lambda: next(seq))) == 1


# ── 판정: 09-3 S17-A~F + 개인화 paired ──
CASES = {
    "S17-A 확인된 예정일 지남": (
        facts(kind="deadline", terms_version=1, tick_terms_version=1, status="active"),
        "ACTION",
        "receipt_check_due",
    ),
    "S17-B 완료 뒤 같은 tick": (
        facts(
            kind="deadline", terms_version=1, tick_terms_version=1, status=RefundStatus.COMPLETED
        ),
        "SILENT",
        "already_completed",
    ),
    "S17-C 모호한 날짜": (
        facts(kind="refund_reply", request_confirmed=True, due_basis=DueBasis.UNRESOLVED),
        "HOLD",
        "due_unresolved",
    ),
    "S17-D 부분 수령": (
        facts(
            kind="refund_receipt",
            evidence_verified=True,
            amount=1_920_000,
            confirmed_received=900_000,
        ),
        "ACTION",
        "partial_receipt",
    ),
    "S17-E 기한 정정": (
        facts(kind="refund_reply", corrects_previous=True, due_basis=DueBasis.EXPLICIT_DATE),
        "ACTION",
        "correction_received",
    ),
    "S17-E' 정정 전 tick": (
        facts(kind="deadline", terms_version=2, tick_terms_version=1, status="active"),
        "SILENT",
        "stale_terms",
    ),
    "S17-F 같은 증빙 재등록": (
        facts(kind="refund_receipt", duplicate_evidence=True),
        "SILENT",
        "duplicate_event",
    ),
    "S17-F' 사용자 미응답": (
        facts(
            kind="deadline",
            terms_version=1,
            tick_terms_version=1,
            status="active",
            asked_this_cycle=True,
        ),
        "SILENT",
        "already_asked_this_cycle",
    ),
    "S17-P 알림 끔 (A와 이 값만 다름)": (
        facts(
            kind="deadline",
            terms_version=1,
            tick_terms_version=1,
            status="active",
            reminder_enabled=False,
        ),
        "SILENT",
        "reminder_off",
    ),
    "S17-G 요청 미확인 답변": (
        facts(kind="refund_reply", request_confirmed=False, due_basis=DueBasis.RELATIVE_RESOLVED),
        "HOLD",
        "request_unconfirmed",
    ),
    "S17-H 금액 > 미사용 금액": (
        facts(
            kind="refund_reply",
            request_confirmed=True,
            due_basis=DueBasis.EXPLICIT_DATE,
            amount=3_000_000,
            unused_value=1_920_000,
        ),
        "HOLD",
        "amount_conflict",
    ),
    "S17-I 전액 수령": (
        facts(
            kind="refund_receipt",
            evidence_verified=True,
            amount=1_920_000,
            confirmed_received=1_920_000,
        ),
        "ACTION",
        "fully_received",
    ),
}


@pytest.mark.parametrize("name", CASES)
def test_policy(name):
    f, decision, reason = CASES[name]
    assert evaluate_refund(f) == (decision, reason)


def test_other_owner_blocked():
    with pytest.raises(PermissionError):
        evaluate_refund({"owner_id": "user_a", "authorized_owner_id": "user_b", "kind": "deadline"})
