"""S17 서비스 계층 단위 검증: 저장소 원자성 · 사용자 격리 · 동시성 · 금액 해석 · 판정 연결."""

import threading
from datetime import date, datetime

import pytest

from app.events.deadline import KST
from app.refund import service
from app.refund.amount import parse_amount
from app.refund.models import AnswerChoice, AnswerIn, CheckIn, ConfirmIn, ReceiptIn, ReplyIn
from app.refund.service import RefundError
from app.refund.store import InMemoryRefundRepository
from app.schemas.refund import RefundReplyCandidate, RefundStatus

NOW = datetime(2026, 12, 18, 10, tzinfo=KST)
TEXT = "남은 금액 192만 원은 다음 주 금요일까지 환불해 드리겠습니다."


def clock():
    return NOW


def reply_in(reply_id="rp-1", **kw) -> ReplyIn:
    cand = dict(
        reply_id=reply_id,
        message_date=date(2026, 12, 18),
        due_quote="다음 주 금요일까지",
        amount_quote="192만 원",
        amount=1_920_000,
    )
    return ReplyIn(
        reply_text=TEXT,
        candidate=RefundReplyCandidate(**cand),
        pass_id="pass_a",
        counterparty_ref="biz_a",
        request_confirmed=True,
        **kw,
    )


def make_active(repo, owner="user_a") -> str:
    out = service.submit_reply(repo, owner, "case-s01", reply_in(), now=clock)
    rid = out.refund.refund.refund_id
    service.confirm(repo, owner, rid, ConfirmIn(expected_terms_version=1), now=clock)
    return rid


def at(m, d):
    return datetime(2026 if m == 12 else 2027, m, d, 9, tzinfo=KST)


def test_reverse_confirmed_receipt_restores_balance_and_is_idempotent():
    from app.refund.models import ReverseReceiptIn

    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    for receipt_id, amount in (("r1", 1_020_000), ("r2", 900_000)):
        service.add_receipt(
            repo,
            "user_a",
            rid,
            ReceiptIn(
                receipt_id=receipt_id,
                amount=amount,
                on=date(2026, 12, 26),
                evidence_ref=receipt_id,
                evidence_hash=receipt_id,
            ),
            now=clock,
        )
    assert service.get_refund(repo, "user_a", rid).refund.status == RefundStatus.COMPLETED
    body = ReverseReceiptIn(expected_receipt_version=2, reason="잘못된 증빙")
    view = service.reverse_receipt(
        repo, "user_a", rid, "r2", body, now=clock, idempotency_key="reverse-r2"
    )
    assert (view.confirmed_received, view.remaining, view.refund.status) == (
        1_020_000,
        900_000,
        RefundStatus.ACTIVE,
    )
    assert len(view.receipt_corrections) == 1
    assert (
        service.reverse_receipt(
            repo, "user_a", rid, "r2", body, now=clock, idempotency_key="reverse-r2"
        )
        == view
    )
    with pytest.raises(RefundError, match="바뀌었어요"):
        service.reverse_receipt(repo, "user_a", rid, "r1", body, now=clock)
    with pytest.raises(RefundError):
        service.reverse_receipt(repo, "other", rid, "r2", body, now=clock)


def test_withdraw_one_of_two_evidence_files_preserves_transaction():
    from app.refund.models import EvidenceIn, WithdrawEvidenceIn

    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=1_920_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="bank-hash",
        ),
        now=clock,
    )
    add = EvidenceIn(
        evidence_id="sms", evidence_ref="sms", evidence_hash="sms-hash", expected_receipt_version=1
    )
    a = service.update_receipt_evidence(repo, "user_a", rid, "r1", add, now=clock)
    assert a.refund.status == RefundStatus.COMPLETED
    body = WithdrawEvidenceIn(expected_receipt_version=2, reason="문자 캡처 오류")
    v = service.update_receipt_evidence(
        repo, "user_a", rid, "r1", body, evidence_id="sms", idempotency_key="withdraw", now=clock
    )
    assert (v.confirmed_received, v.remaining, v.refund.status) == (
        1_920_000,
        0,
        RefundStatus.COMPLETED,
    )
    assert (
        service.update_receipt_evidence(
            repo,
            "user_a",
            rid,
            "r1",
            body,
            evidence_id="sms",
            idempotency_key="withdraw",
            now=clock,
        )
        == v
    )
    last = WithdrawEvidenceIn(expected_receipt_version=3, reason="은행 캡처 철회")
    v = service.update_receipt_evidence(
        repo, "user_a", rid, "r1", last, evidence_id="legacy-r1", now=clock
    )
    assert (v.confirmed_received, v.remaining, v.refund.status) == (
        0,
        1_920_000,
        RefundStatus.ACTIVE,
    )
    assert v.refund.receipts[0].status == "pending"


def test_confirm_correction_of_completed_promise_restores_active():
    from app.refund.models import ConversationCorrectionIn

    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="paid",
            amount=1_920_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="hash",
        ),
        now=clock,
    )
    previous = service.get_refund(repo, "user_a", rid)
    assert previous.refund.status == RefundStatus.COMPLETED
    body = ConversationCorrectionIn(
        text="총액은 200만 원이었어요",
        message_date=date(2026, 12, 27),
        corrects_reply_id=previous.replies[-1].reply_id,
        expected_terms_version=1,
        proposed_amount=2_000_000,
    )
    staged = service.correct_pending_conversation(repo, "user_a", rid, body, now=clock)
    assert staged.refund.status == RefundStatus.COMPLETED
    assert staged.refund.amount == 1_920_000
    assert staged.pending_terms.amount == 2_000_000
    confirmed = service.confirm(repo, "user_a", rid, ConfirmIn(expected_terms_version=1), now=clock)
    assert confirmed.refund.status == RefundStatus.ACTIVE
    assert confirmed.refund.amount == 2_000_000
    assert confirmed.remaining == 80_000
    assert confirmed.refund.terms_version == 2
    assert confirmed.terms_history[0].amount == 1_920_000


def test_correct_active_amount_completes_only_after_confirmation():
    from app.refund.models import ConversationCorrectionIn

    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="paid",
            amount=900_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="hash",
        ),
        now=clock,
    )
    old = service.get_refund(repo, "user_a", rid)
    correction = ConversationCorrectionIn(
        text="총액을 90만 원으로 정정해요",
        message_date=date(2026, 12, 27),
        corrects_reply_id=old.replies[-1].reply_id,
        expected_terms_version=1,
        proposed_amount=900_000,
    )
    draft = service.correct_pending_conversation(repo, "user_a", rid, correction, now=clock)
    assert draft.refund.status == RefundStatus.ACTIVE and draft.remaining == 1_020_000
    assert draft.pending_terms.amount == 900_000
    confirmed = service.confirm(repo, "user_a", rid, ConfirmIn(expected_terms_version=1), now=clock)
    assert confirmed.refund.status == RefundStatus.COMPLETED and confirmed.remaining == 0


# ── 금액 해석 (모델 숫자 대신 서버가 원문을 읽는다) ──
@pytest.mark.parametrize(
    "quote,expected",
    [
        ("192만 원", 1_920_000),
        ("1,920,000원", 1_920_000),
        ("1920000원", 1_920_000),
        ("190만 5천원", 1_905_000),
        ("환불금 192만원을 드립니다", 1_920_000),
        ("100만 원 중 50만 원", None),  # 두 금액 → 고르지 않음
        ("전액 환불", None),
        (None, None),
    ],
)
def test_parse_amount(quote, expected):
    assert parse_amount(quote) == expected


# ── 저장소 ──
def test_unit_rolls_back_everything_on_error():
    repo = InMemoryRefundRepository()
    make_active(repo)
    before = repo.read("user_a")
    with pytest.raises(RuntimeError), repo.unit("user_a") as led:
        led.seen_keys.add("x")
        led.next_sequence()
        led.promises.clear()
        raise RuntimeError("저장 실패")
    after = repo.read("user_a")
    assert after.seen_keys == before.seen_keys
    assert after.last_sequence == before.last_sequence
    assert after.promises == before.promises


def test_failed_request_leaves_no_event_or_sequence():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    seq = repo.read("user_a").last_sequence
    with pytest.raises(RefundError) as e:  # 이벤트를 만든 뒤 충돌로 실패
        service.add_receipt(
            repo, "user_a", rid, ReceiptIn(receipt_id="r1", amount=1, on=date(2026, 12, 26))
        )
        service.add_receipt(
            repo, "user_a", rid, ReceiptIn(receipt_id="r1", amount=2, on=date(2026, 12, 26))
        )
    assert e.value.code == "receipt_conflict"
    led = repo.read("user_a")
    assert led.last_sequence == seq + 1  # 첫 수령만 남는다
    assert [ev.source_ref for ev in led.events].count("r1") == 1


def test_read_returns_a_copy():
    repo = InMemoryRefundRepository()
    make_active(repo)
    repo.read("user_a").promises.clear()
    assert len(repo.read("user_a").promises) == 1


def test_sequence_is_per_user_and_monotonic():
    repo = InMemoryRefundRepository()
    make_active(repo, "user_a")
    make_active(repo, "user_b")
    service.check(repo, "user_a", CheckIn(as_of=at(12, 26)), now=clock)
    seqs = [ev.sequence for ev in repo.read("user_a").events]
    assert seqs == sorted(seqs) == list(range(1, len(seqs) + 1))
    assert [ev.sequence for ev in repo.read("user_b").events] == [1]


def test_tick_seen_keys_saved_with_events():
    repo = InMemoryRefundRepository()
    make_active(repo)
    out = service.check(repo, "user_a", CheckIn(as_of=at(12, 26)), now=clock)
    led = repo.read("user_a")
    assert len(out.events) == 1 and len(led.seen_keys) == 1
    assert out.events[0].event_id in {ev.event_id for ev in led.events}


def test_concurrent_same_evidence_counted_once():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    barrier = threading.Barrier(8)

    def post(i):
        barrier.wait()
        service.add_receipt(
            repo,
            "user_a",
            rid,
            ReceiptIn(
                receipt_id=f"r{i}",
                amount=100_000,
                on=date(2026, 12, 26),
                evidence_ref="t.png",
                evidence_hash="same",
            ),
            now=clock,
        )

    threads = [threading.Thread(target=post, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert repo.read("user_a").promises[rid].confirmed_received() == 100_000


def test_concurrent_checks_tick_once():
    repo = InMemoryRefundRepository()
    make_active(repo)
    barrier = threading.Barrier(8)
    results = []

    def run():
        barrier.wait()
        results.append(
            len(service.check(repo, "user_a", CheckIn(as_of=at(12, 26)), now=clock).events)
        )

    threads = [threading.Thread(target=run) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [0] * 7 + [1]


# ── 전이 규칙 ──
def test_confirm_never_completes():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    v = service.confirm(repo, "user_a", rid, ConfirmIn(expected_terms_version=1), now=clock)
    assert v.refund.status is RefundStatus.ACTIVE


def test_completion_only_via_evidence_and_full_sum():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(receipt_id="r1", amount=1_920_000, on=date(2026, 12, 26)),
        now=clock,
    )
    assert repo.read("user_a").promises[rid].status is RefundStatus.ACTIVE  # 증빙 없음
    service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=1_920_000,
            on=date(2026, 12, 26),
            evidence_ref="t.png",
            evidence_hash="h",
        ),
        now=clock,
    )
    assert repo.read("user_a").promises[rid].status is RefundStatus.COMPLETED


def test_unknown_amount_never_completes():
    repo = InMemoryRefundRepository()
    body = reply_in()
    body = body.model_copy(
        update={
            "candidate": body.candidate.model_copy(update={"amount_quote": None, "amount": None})
        }
    )
    rid = service.submit_reply(repo, "user_a", "c", body, now=clock).refund.refund.refund_id
    service.confirm(repo, "user_a", rid, ConfirmIn(expected_terms_version=1), now=clock)
    out = service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=5_000_000,
            on=date(2026, 12, 26),
            evidence_ref="t.png",
            evidence_hash="h",
        ),
        now=clock,
    )
    assert out.reasons[0] == "amount_unknown"
    assert repo.read("user_a").promises[rid].status is RefundStatus.ACTIVE


def test_user_supplied_amount_at_confirm_enables_completion():
    repo = InMemoryRefundRepository()
    body = reply_in()
    body = body.model_copy(
        update={
            "candidate": body.candidate.model_copy(update={"amount_quote": None, "amount": None})
        }
    )
    rid = service.submit_reply(repo, "user_a", "c", body, now=clock).refund.refund.refund_id
    service.confirm(
        repo, "user_a", rid, ConfirmIn(expected_terms_version=1, amount=500_000), now=clock
    )
    out = service.add_receipt(
        repo,
        "user_a",
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=500_000,
            on=date(2026, 12, 26),
            evidence_ref="t.png",
            evidence_hash="h",
        ),
        now=clock,
    )
    assert out.reasons[0] == "fully_received"


def test_active_confirm_rejects_overrides():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    with pytest.raises(RefundError) as e:
        service.confirm(
            repo, "user_a", rid, ConfirmIn(expected_terms_version=1, due_on=date(2027, 1, 1))
        )
    assert e.value.code == "invalid_override"


def test_followup_draft_tracks_terms_version():
    repo = InMemoryRefundRepository()
    rid = make_active(repo)
    service.answer(
        repo,
        "user_a",
        rid,
        AnswerIn(answer=AnswerChoice.NOT_RECEIVED, expected_terms_version=1),
        now=clock,
    )
    service.answer(
        repo,
        "user_a",
        rid,
        AnswerIn(
            answer=AnswerChoice.DUE_CHANGED, expected_terms_version=1, new_due_on=date(2027, 1, 8)
        ),
        now=clock,
    )
    out = service.answer(
        repo,
        "user_a",
        rid,
        AnswerIn(answer=AnswerChoice.NOT_RECEIVED, expected_terms_version=2),
        now=clock,
    )
    drafts = sorted(out.refund.followups, key=lambda d: d.terms_version)
    assert [(d.terms_version, d.status.value) for d in drafts] == [
        (1, "invalidated"),
        (2, "pending_approval"),
    ]
    assert "2027-01-08" in drafts[1].body


def test_cases_and_events_never_cross_owner():
    repo = InMemoryRefundRepository()
    make_active(repo, "user_a")
    make_active(repo, "user_b")
    for owner in ("user_a", "user_b"):
        led = repo.read(owner)
        assert {ev.owner_id for ev in led.events} == {owner}
        assert {p.owner_id for p in led.promises.values()} == {owner}
