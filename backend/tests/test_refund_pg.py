"""실제 Postgres에서 S17 원장 복원, 삭제, 트랜잭션과 격리를 확인한다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app.refund import service
from app.refund.models import FollowupDraft, ReceiptIn, ReverseReceiptIn
from app.refund.store import PgRefundRepository
from app.schemas import DraftStatus
from app.schemas.refund import RefundStatus
from app.session import owner_for
from tests.test_refund_service import clock, make_active


def bind(pool, session_id):
    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, created_at, last_seen) VALUES (%s, 0, 0)",
            (session_id,),
        )
    owner = owner_for(session_id)
    repo = PgRefundRepository(pool)
    repo.bind(owner, session_id)
    return owner, repo


def test_restart_reversal_and_session_deletion(pg_pool):
    owner, repo = bind(pg_pool, "pg-refund-one")
    other, repo2 = bind(pg_pool, "pg-refund-two")
    rid = make_active(repo, owner)
    for key, amount in (("first", 1_020_000), ("second", 900_000)):
        service.add_receipt(
            repo,
            owner,
            rid,
            ReceiptIn(
                receipt_id=key,
                amount=amount,
                on=date(2026, 12, 26),
                evidence_ref=key,
                evidence_hash=key,
            ),
            now=clock,
        )
    assert service.get_refund(repo2, owner, rid).refund.status == RefundStatus.COMPLETED
    with repo.unit(owner) as ledger:
        ledger.followups["pending"] = FollowupDraft(
            draft_id="pending",
            refund_id=rid,
            terms_version=1,
            body="기존 문의",
            created_at=clock(),
        )
    with pytest.raises(service.RefundError):
        service.get_refund(repo2, other, rid)
    req = ReverseReceiptIn(expected_receipt_version=2, reason="증빙 오류")
    v = service.reverse_receipt(
        repo2, owner, rid, "second", req, idempotency_key="reversal", now=clock
    )
    assert (v.confirmed_received, v.remaining, v.refund.status) == (
        1_020_000,
        900_000,
        RefundStatus.ACTIVE,
    )
    assert v.followups[0].status == DraftStatus.INVALIDATED
    restarted = PgRefundRepository(pg_pool)
    assert service.get_refund(restarted, owner, rid).receipt_corrections == v.receipt_corrections
    assert (
        service.reverse_receipt(
            restarted, owner, rid, "second", req, idempotency_key="reversal", now=clock
        )
        == v
    )
    make_active(repo2, other)
    with pg_pool.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE session_id = %s", ("pg-refund-one",))
    assert restarted.read(owner).promises == {}
    assert len(restarted.read(other).promises) == 1


def test_postgres_rollback_and_concurrent_idempotency(pg_pool):
    owner, repo = bind(pg_pool, "pg-refund-race")
    rid = make_active(repo, owner)
    with pytest.raises(RuntimeError), repo.unit(owner) as ledger:
        ledger.promises.clear()
        ledger.receipt_corrections.append({"reason": "not committed"})
        raise RuntimeError("fail")
    assert rid in repo.read(owner).promises
    assert repo.read(owner).receipt_corrections == []
    body = ReceiptIn(
        receipt_id="race",
        amount=900_000,
        on=date(2026, 12, 26),
        evidence_ref="ref",
        evidence_hash="hash",
    )

    def submit(_):
        return service.add_receipt(repo, owner, rid, body, idempotency_key="same", now=clock)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(submit, range(2)))
    assert results[0] == results[1]
    assert repo.read(owner).promises[rid].confirmed_received() == 900_000


def test_multiple_evidence_and_confirmed_correction_survive_reload(pg_pool):
    from app.refund.models import (
        ConfirmIn,
        ConversationCorrectionIn,
        EvidenceIn,
        WithdrawEvidenceIn,
    )

    owner, repo = bind(pg_pool, "pg-multi-evidence")
    rid = make_active(repo, owner)
    service.add_receipt(
        repo,
        owner,
        rid,
        ReceiptIn(
            receipt_id="payment",
            amount=1_920_000,
            on=date(2026, 12, 26),
            evidence_ref="bank",
            evidence_hash="bank-hash",
        ),
        now=clock,
    )
    service.update_receipt_evidence(
        repo,
        owner,
        rid,
        "payment",
        EvidenceIn(
            evidence_id="sms",
            evidence_ref="sms",
            evidence_hash="sms-hash",
            expected_receipt_version=1,
        ),
        now=clock,
    )
    v = service.update_receipt_evidence(
        repo,
        owner,
        rid,
        "payment",
        WithdrawEvidenceIn(expected_receipt_version=2, reason="오류"),
        evidence_id="sms",
        now=clock,
        idempotency_key="withdraw",
    )
    assert v.confirmed_received == 1_920_000 and v.refund.status == RefundStatus.COMPLETED
    fresh = PgRefundRepository(pg_pool)
    v = service.get_refund(fresh, owner, rid)
    assert v.refund.receipts[0].evidence_items[1].withdrawn is True
    correction = ConversationCorrectionIn(
        text="전체 약속액은 200만 원이에요.",
        message_date=date(2026, 12, 27),
        corrects_reply_id=v.replies[-1].reply_id,
        expected_terms_version=1,
        proposed_amount=2_000_000,
    )
    service.correct_pending_conversation(fresh, owner, rid, correction, now=clock)
    view = service.confirm(
        PgRefundRepository(pg_pool), owner, rid, ConfirmIn(expected_terms_version=1), now=clock
    )
    assert (view.refund.status, view.remaining) == (RefundStatus.ACTIVE, 80_000)
    assert view.terms_history[0].amount == 1_920_000


def test_schedule_and_receipt_allocation_survive_restart_and_delete(pg_pool):
    from app.refund.models import AllocateReceiptIn
    from tests.test_refund_schedule import schedule

    owner, repo = bind(pg_pool, "pg-schedule")
    other, second = bind(pg_pool, "pg-other-schedule")
    rid = make_active(repo, owner)
    service.save_schedule(repo, owner, rid, schedule(), now=clock)
    service.add_receipt(
        repo,
        owner,
        rid,
        ReceiptIn(
            receipt_id="r1",
            amount=330_000,
            on=date(2026, 12, 28),
            evidence_ref="bank",
            evidence_hash="h1",
        ),
        now=clock,
    )
    service.allocate_receipt(
        repo,
        owner,
        rid,
        "i1",
        AllocateReceiptIn(receipt_id="r1", expected_terms_version=2, expected_receipt_version=1),
        now=clock,
    )
    fresh = PgRefundRepository(pg_pool)
    v = service.get_refund(fresh, owner, rid)
    assert v.schedule["installments"][0]["status"] == "paid"
    assert v.schedule["installments"][0]["received"] == 330_000
    assert v.schedule["installments"][1]["received"] == 0
    with pytest.raises(service.RefundError):
        service.get_refund(second, other, rid)
    with pg_pool.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE session_id = %s", ("pg-schedule",))
    assert fresh.read(owner).schedules == {}


def test_api_session_restart_isolation_and_delete(pg_pool):
    from pathlib import Path

    from fastapi.testclient import TestClient

    from app.main import app
    from app.schemas import Case, Decision, ReasonCode
    from app.session import COOKIE, PgSessionRegistry, SessionCreateLimiter

    fixtures = Path(__file__).parent / "fixtures"
    old = app.state.sessions, app.state.session_limiter, app.state.refund_repo

    def registry():
        return PgSessionRegistry(pg_pool, fixtures, ttl_s=3600, max_sessions=20)

    app.state.sessions = registry()
    app.state.session_limiter = SessionCreateLimiter(limit=100, window_s=600)
    app.state.refund_repo = PgRefundRepository(pg_pool)
    try:
        a = TestClient(app)
        b = TestClient(app)
        assert a.post("/api/session").status_code == 201
        assert b.post("/api/session").status_code == 201
        sid = a.cookies[COOKIE]
        store = app.state.sessions.get(sid)
        p = store.list_passes()[0]
        store.save_case(
            Case(
                case_id="pg-case",
                pass_id=p.pass_id,
                notice_id="n",
                decision=Decision.HOLD,
                reasons=[ReasonCode.MISSING_CONTRACT_INFO],
                summary="확인",
                created_at=clock(),
            )
        )
        data = {
            "text": "센터에서 90만 원 먼저 보내준대요.",
            "message_date": "2026-12-18",
            "context": {
                "amount_scope": "partial",
                "agreed_total": 1_920_000,
                "due_on": "2026-12-30",
                "payment_status": "unknown",
                "request_status": "requested",
            },
        }
        created = a.post("/api/cases/pg-case/refund-conversation", json=data)
        assert created.status_code == 202, created.text
        rid = created.json()["refund"]["refund"]["refund_id"]
        assert b.get(f"/api/refunds/{rid}").status_code == 404
        review_body = {
            "as_of": "2026-12-18",
            "question": "90만원을 3개월에 분할 환불",
            "original_amount": 900000,
            "offered_total": 1000000,
            "installments": [330000, 330000, 330000],
        }
        url = f"/api/refunds/{rid}/payment-plan-review"
        assert b.post(url, json=review_body).status_code == 404
        legal = a.post(url, json=review_body)
        assert legal.status_code == 200
        assert legal.json()["installment_sum"] == 990000
        assert legal.json()["decision"] == "HOLD"
        app.state.sessions = registry()
        app.state.refund_repo = PgRefundRepository(pg_pool)
        reloaded = a.get(f"/api/refunds/{rid}")
        assert reloaded.status_code == 200, reloaded.text
        assert reloaded.json()["replies"][0]["conversation_context"]["agreed_total"] == 1_920_000
        original = reloaded.json()["replies"][0]["reply_id"]
        owner = owner_for(sid)
        with app.state.refund_repo.unit(owner) as ledger:
            ledger.followups["pending-correction"] = FollowupDraft(
                draft_id="pending-correction",
                refund_id=rid,
                terms_version=1,
                body="이전 내용을 전제로 한 초안",
                created_at=clock(),
            )
        correction_body = {
            "text": "제가 잘못 말했어요. 60만 원이에요.",
            "message_date": "2026-12-19",
            "corrects_reply_id": original,
            "expected_terms_version": 1,
        }
        corrected = a.post(
            f"/api/refunds/{rid}/conversation-corrections",
            json=correction_body,
            headers={"Idempotency-Key": "correct-once"},
        )
        assert corrected.status_code == 200, corrected.text
        revised = corrected.json()
        assert revised["refund"]["amount"] is None
        assert revised["refund"]["due_on"] is None
        assert revised["refund"]["terms_version"] == 2
        assert revised["followups"][0]["status"] == "invalidated"
        assert [r["reply_text"] for r in revised["replies"]] == [
            data["text"],
            "제가 잘못 말했어요. 60만 원이에요.",
        ]
        assert revised["replies"][1]["corrects_reply_id"] == original
        replay = a.post(
            f"/api/refunds/{rid}/conversation-corrections",
            json=correction_body,
            headers={"Idempotency-Key": "correct-once"},
        )
        assert replay.json() == revised
        app.state.sessions = registry()
        app.state.refund_repo = PgRefundRepository(pg_pool)
        assert a.get(f"/api/refunds/{rid}").json()["replies"] == revised["replies"]
        assert a.delete("/api/session").status_code in (200, 204)
        with pg_pool.connection() as conn:
            assert (
                conn.execute(
                    "SELECT count(*) FROM refund_ledgers WHERE session_id = %s", (sid,)
                ).fetchone()[0]
                == 0
            )
            assert (
                conn.execute(
                    "SELECT count(*) FROM sessions WHERE session_id = %s", (b.cookies[COOKIE],)
                ).fetchone()[0]
                == 1
            )
    finally:
        app.state.sessions, app.state.session_limiter, app.state.refund_repo = old
