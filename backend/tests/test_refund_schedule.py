from datetime import date

import pytest
from pydantic import ValidationError

from app.refund import service
from app.refund.models import (
    AllocateReceiptIn,
    EvidenceIn,
    InstallmentInput,
    ReceiptIn,
    ReverseReceiptIn,
    SaveScheduleIn,
    WithdrawEvidenceIn,
)
from app.refund.store import InMemoryRefundRepository
from app.schemas.refund import RefundStatus
from tests.test_refund_service import clock, make_active


def schedule(version=1, **kwargs):
    return SaveScheduleIn(
        expected_terms_version=version,
        agreed_total=1_000_000,
        confirmed_by_user=True,
        installments=[
            InstallmentInput(installment_id="i1", amount=330_000, due_on=date(2026, 12, 31)),
            InstallmentInput(installment_id="i2", amount=330_000, due_on=date(2027, 1, 31)),
            InstallmentInput(installment_id="i3", amount=340_000, due_on=date(2027, 2, 28)),
        ],
        **kwargs,
    )


def test_schedule_amount_dates_and_confirmation_required():
    with pytest.raises(ValidationError):
        SaveScheduleIn(
            expected_terms_version=1,
            agreed_total=1_000_000,
            confirmed_by_user=True,
            installments=[
                InstallmentInput(installment_id=str(n), amount=330_000, due_on=date(2026, 12, 31))
                for n in range(3)
            ],
        )
    with pytest.raises(ValidationError):
        SaveScheduleIn(
            expected_terms_version=1,
            agreed_total=1,
            confirmed_by_user=False,
            installments=[
                InstallmentInput(installment_id="i", amount=1, due_on=date(2026, 12, 31))
            ],
        )


def test_original_amount_mismatch_never_changes_existing_terms():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    body = schedule().model_copy(update={"expected_original_amount": 900_000})
    with pytest.raises(service.RefundError, match="기존 금액"):
        service.save_schedule(repo, "user_a", rid, body, now=clock)
    assert service.get_refund(repo, "user_a", rid).refund.amount == 1_920_000


def test_schedule_allocation_reversal_and_replacement_history():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    saved = service.save_schedule(
        repo, "user_a", rid, schedule(), now=clock, idempotency_key="plan"
    )
    assert saved.schedule["original_amount"] == 1_920_000
    assert saved.refund.amount == 1_000_000 and saved.refund.terms_version == 2
    assert (
        service.save_schedule(repo, "user_a", rid, schedule(), now=clock, idempotency_key="plan")
        == saved
    )
    receipt = ReceiptIn(
        receipt_id="r1",
        amount=200_000,
        on=date(2026, 12, 28),
        evidence_ref="bank",
        evidence_hash="hash",
    )
    service.add_receipt(repo, "user_a", rid, receipt, now=clock)
    body = AllocateReceiptIn(receipt_id="r1", expected_terms_version=2, expected_receipt_version=1)
    view = service.allocate_receipt(
        repo, "user_a", rid, "i1", body, idempotency_key="allocation", now=clock
    )
    assert (
        view.schedule["installments"][0]["received"],
        view.schedule["installments"][0]["remaining"],
        view.schedule["installments"][0]["status"],
    ) == (200_000, 130_000, "partial")
    assert (
        service.allocate_receipt(
            repo, "user_a", rid, "i1", body, idempotency_key="allocation", now=clock
        )
        == view
    )
    with pytest.raises(service.RefundError, match="연결"):
        service.allocate_receipt(repo, "user_a", rid, "i2", body, now=clock)
    with pytest.raises(service.RefundError):
        service.get_refund(repo, "other", rid)
    reverse = ReverseReceiptIn(expected_receipt_version=1, reason="잘못된 수령")
    v = service.reverse_receipt(repo, "user_a", rid, "r1", reverse, now=clock)
    assert v.schedule["installments"][0]["received"] == 0
    assert v.remaining == 1_000_000 and v.refund.status == RefundStatus.ACTIVE
    with pytest.raises(service.RefundError, match="해제"):
        service.save_schedule(repo, "user_a", rid, schedule(version=2), now=clock)
    replaced = service.save_schedule(
        repo, "user_a", rid, schedule(version=2, allow_unlink_allocations=True), now=clock
    )
    assert replaced.schedule["allocations"] == {}
    assert replaced.schedule_history[0].allocations == {"r1": "i1"}
    assert replaced.refund.receipts[0].status == "reversed"


def test_overallocation_and_stale_conditions_are_rejected():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.save_schedule(repo, "user_a", rid, schedule(), now=clock)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="large",
            amount=500_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="hash",
        ),
        now=clock,
    )
    body = AllocateReceiptIn(
        receipt_id="large", expected_terms_version=2, expected_receipt_version=1
    )
    with pytest.raises(service.RefundError, match="회차 잔액"):
        service.allocate_receipt(repo, "user_a", rid, "i1", body, now=clock)
    stale = body.model_copy(update={"expected_terms_version": 1})
    with pytest.raises(service.RefundError, match="바뀌었어요"):
        service.allocate_receipt(repo, "user_a", rid, "i1", stale, now=clock)


def test_unlink_preserves_receipt_and_records_history():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.save_schedule(repo, "user_a", rid, schedule(), now=clock)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r",
            amount=330_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="hash",
        ),
        now=clock,
    )
    body = AllocateReceiptIn(receipt_id="r", expected_terms_version=2, expected_receipt_version=1)
    service.allocate_receipt(repo, "user_a", rid, "i1", body, now=clock)
    result = service.unlink_receipt(
        repo, "user_a", rid, "i1", body, idempotency_key="unlink", now=clock
    )
    assert result.schedule["installments"][0]["received"] == 0
    assert result.confirmed_received == 330_000
    assert [a["action"] for a in result.schedule_adjustments] == ["linked", "unlinked"]
    assert (
        service.unlink_receipt(repo, "user_a", rid, "i1", body, idempotency_key="unlink", now=clock)
        == result
    )


def test_withdrawn_evidence_recalculates_allocated_installment():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.save_schedule(repo, "user_a", rid, schedule(), now=clock)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=330_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="bank-hash",
        ),
        now=clock,
    )
    service.update_receipt_evidence(
        repo,
        "user_a",
        rid,
        "r1",
        EvidenceIn(
            evidence_id="sms",
            evidence_ref="sms",
            evidence_hash="sms-hash",
            expected_receipt_version=1,
        ),
        now=clock,
    )
    service.allocate_receipt(
        repo,
        "user_a",
        rid,
        "i1",
        AllocateReceiptIn(receipt_id="r1", expected_terms_version=2, expected_receipt_version=2),
        now=clock,
    )
    v = service.update_receipt_evidence(
        repo,
        "user_a",
        rid,
        "r1",
        WithdrawEvidenceIn(expected_receipt_version=2, reason="문자 오류"),
        evidence_id="sms",
        now=clock,
    )
    assert v.schedule["installments"][0]["status"] == "paid"
    v = service.update_receipt_evidence(
        repo,
        "user_a",
        rid,
        "r1",
        WithdrawEvidenceIn(expected_receipt_version=3, reason="은행 내역 오류"),
        evidence_id="legacy-r1",
        now=clock,
    )
    assert v.schedule["installments"][0]["received"] == 0
    assert v.schedule["installments"][0]["remaining"] == 330_000
