"""S17 상태 전이. 라우터는 이 파일의 공개 함수만 부른다.

전이 (RefundStatus)
  답변 접수 ──► pending_review ──confirm──► active ──수령(증빙 확인, 합 ≥ 금액)──► completed
                  (후보, 판정 202)            │  ▲
                                             │  └ confirm: 대기 중 업체 정정 반영 (terms_version+1)
                                             └ answer due_changed: 사용자가 바뀐 기한 입력 (+1)

불변식
- completed는 _settle만 만든다. 증빙 확인된 수령 합 ≥ 약속 금액이고 대기 수령이 없을 때만
- 조건(기한·금액)이 바뀌는 곳은 _apply_terms 하나. terms_version+1 → 옛 D+1 tick 키가 죽고,
  대기 중 후속 문의 초안은 invalidated
- 판정은 app/events/refund.evaluate_refund만 한다. 여기서는 서버가 정규화한 사실만 넘긴다
- 금액은 서버가 원문 인용에서 읽은 값만 쓴다(parse_amount). 모델 금액은 대조용
- 모든 변경은 repo.unit(owner) 안에서. 예외면 이벤트·키·순번·멱등 기록까지 전부 버려진다
"""

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import datetime

from app.events.deadline import KST
from app.events.refund import check_refund_deadlines, evaluate_refund, refund_check_key, resolve_due
from app.schemas import (
    AgreementKind,
    AgreementRef,
    Decision,
    DraftStatus,
    EventEnvelope,
    EventKind,
    Preference,
    SourceKind,
)
from app.schemas.common import Schema
from app.schemas.refund import (
    DueBasis,
    ReceiptEvidence,
    ReceiptStatus,
    RefundCase,
    RefundPromise,
    RefundReceipt,
    RefundStatus,
)
from app.schemas.refund import RefundReasonCode as R

from .amount import parse_amount
from .models import (
    AllocateReceiptIn,
    AnswerChoice,
    AnswerIn,
    CheckIn,
    CheckOut,
    ConfirmIn,
    FollowupDraft,
    Outcome,
    OwnerLedger,
    PendingTerms,
    ReceiptIn,
    RefundDetail,
    RefundView,
    ReplyIn,
    ReplyView,
    SavedSchedule,
    SaveScheduleIn,
    StoredReply,
    TermsRecord,
)
from .store import RefundRepository

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    return datetime.now(KST)


class RefundError(Exception):
    """code는 API 오류 코드 그대로. 상태 코드 매핑은 api.py."""

    def __init__(self, code: str, message: str, **extra) -> None:
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


CHECKLIST = {
    R.REQUEST_UNCONFIRMED: "업체에 실제로 환불을 요청했는지 확인해 주세요",
    R.DUE_UNRESOLVED: "답변에 정확한 날짜가 없어요. 업체에 날짜를 물어보거나 직접 정해 주세요",
    R.AMOUNT_CONFLICT: "답변 금액이 남은 금액·원문과 맞는지 확인해 주세요",
    R.AMOUNT_UNKNOWN: "약속 금액을 몰라서 완료를 판단할 수 없어요. 금액을 확인해 주세요",
    R.RECEIPT_UNVERIFIED: "입금 내역(증빙)을 올려 주세요. 증빙 확인 전에는 받은 금액에 넣지 않아요",
}


# ── 공개 함수 (라우터가 부른다) ───────────────────────────────
def submit_reply(
    repo: RefundRepository,
    owner: str,
    case_id: str,
    body: ReplyIn,
    *,
    now: Clock = system_clock,
    idempotency_key: str | None = None,
) -> Outcome:
    return _run(
        repo,
        owner,
        idempotency_key,
        ("reply", case_id, body),
        Outcome,
        lambda led: _submit_reply(led, case_id, body, now()),
    )


def confirm(
    repo: RefundRepository,
    owner: str,
    refund_id: str,
    body: ConfirmIn,
    *,
    now: Clock = system_clock,
    idempotency_key: str | None = None,
) -> RefundView:
    return _run(
        repo,
        owner,
        idempotency_key,
        ("confirm", refund_id, body),
        RefundView,
        lambda led: _confirm(led, refund_id, body, now()),
    )


def add_receipt(
    repo: RefundRepository,
    owner: str,
    refund_id: str,
    body: ReceiptIn,
    *,
    now: Clock = system_clock,
    idempotency_key: str | None = None,
) -> Outcome:
    return _run(
        repo,
        owner,
        idempotency_key,
        ("receipt", refund_id, body),
        Outcome,
        lambda led: _add_receipt(led, _get(led, refund_id), body, now()),
    )


def correct_pending_conversation(
    repo, owner, refund_id, body, *, now=system_clock, idempotency_key=None
):
    return _run(
        repo,
        owner,
        idempotency_key,
        ("conversation_correction", refund_id, body),
        RefundView,
        lambda led: _correct_pending_conversation(led, refund_id, body, now()),
    )


def _correct_pending_conversation(led, refund_id, body, at):
    p = _get(led, refund_id)
    if p.status is RefundStatus.CANCELLED:
        raise RefundError("not_pending_review", "중단된 환불은 이 방법으로 정정할 수 없어요")
    _require_version(p, body.expected_terms_version)
    old = led.replies.get(body.corrects_reply_id)
    if old is None or old.refund_id != refund_id:
        raise RefundError("not_found", "정정할 대화를 찾지 못했어요")
    latest = next(
        (
            led.replies[ref]
            for ref in reversed(p.source_refs)
            if ref in led.replies and led.replies[ref].refund_id == refund_id
        ),
        None,
    )
    if latest is None or latest.reply_id != old.reply_id:
        raise RefundError("stale_reply", "최신 대화를 확인한 뒤 다시 정정해 주세요")
    if p.refund_id in led.pending_terms:
        raise RefundError("correction_pending", "먼저 기존 정정 제안을 확인해 주세요")
    if p.status is not RefundStatus.PENDING_REVIEW and (
        body.proposed_amount is None and body.proposed_due_on is None
    ):
        raise RefundError("missing_terms", "바꿀 환불액 또는 지급일을 입력해 주세요")
    reply_id = _new_id("correction")
    from app.schemas.refund import RefundReplyCandidate

    candidate = RefundReplyCandidate(
        reply_id=reply_id, message_date=body.message_date, corrects_reply_id=body.corrects_reply_id
    )
    led.replies[reply_id] = StoredReply(
        reply_id=reply_id,
        refund_id=refund_id,
        payload_hash=_hash(body.model_dump(mode="json")),
        reply_text=body.text,
        candidate=candidate,
        received_at=at,
    )
    if p.status is RefundStatus.PENDING_REVIEW:
        p = _apply_terms(
            led,
            p,
            due_on=None,
            due_basis=DueBasis.UNRESOLVED,
            amount=None,
            source_ref=reply_id,
            at=at,
        )
    else:
        led.pending_terms[refund_id] = PendingTerms(
            reply_id=reply_id,
            due_on=body.proposed_due_on or p.due_on,
            due_basis=DueBasis.EXPLICIT_DATE if body.proposed_due_on else p.due_basis,
            amount=body.proposed_amount if body.proposed_amount is not None else p.amount,
            received_at=at,
        )
        _invalidate_followups(led, refund_id)
    ev = _event(led, p, EventKind.REFUND_REPLY, reply_id, body, at)
    _record(
        led,
        p,
        ev.event_id,
        Decision.HOLD,
        R.AMOUNT_UNKNOWN,
        at,
        summary="정정 내용을 기록했어요. 바뀐 조건을 확인해 주세요",
    )
    return _view(led, p)


def reverse_receipt(
    repo, owner, refund_id, receipt_id, body, *, now=system_clock, idempotency_key=None
):
    return _run(
        repo,
        owner,
        idempotency_key,
        ("reverse_receipt", refund_id + "/" + receipt_id, body),
        RefundView,
        lambda led: _reverse_receipt(led, refund_id, receipt_id, body, now()),
    )


def _evidence_items(receipt):
    if receipt.evidence_items:
        return list(receipt.evidence_items)
    if receipt.evidence_ref and receipt.evidence_hash:
        return [
            ReceiptEvidence(
                evidence_id="legacy-" + receipt.receipt_id,
                evidence_ref=receipt.evidence_ref,
                evidence_hash=receipt.evidence_hash,
            )
        ]
    return []


def update_receipt_evidence(
    repo,
    owner,
    refund_id,
    receipt_id,
    body,
    *,
    evidence_id=None,
    now=system_clock,
    idempotency_key=None,
):
    op = "withdraw_evidence" if evidence_id is not None else "attach_evidence"
    return _run(
        repo,
        owner,
        idempotency_key,
        (op, refund_id + "/" + receipt_id + "/" + (evidence_id or ""), body),
        RefundView,
        lambda led: _update_receipt_evidence(led, refund_id, receipt_id, body, evidence_id, now()),
    )


def _update_receipt_evidence(led, refund_id, receipt_id, body, evidence_id, at):
    p = _get(led, refund_id)
    if p.status not in (RefundStatus.ACTIVE, RefundStatus.COMPLETED):
        raise RefundError("not_active", "진행 중이거나 완료된 약속만 변경할 수 있어요")
    if p.receipt_version != body.expected_receipt_version:
        raise RefundError("stale_receipts", "수령 내역이 바뀌었어요")
    old = next((r for r in p.receipts if r.receipt_id == receipt_id), None)
    if old is None:
        raise RefundError("not_found", "수령 내역이 없어요")
    if old.status is ReceiptStatus.REVERSED:
        raise RefundError("receipt_reversed", "취소된 거래에는 증빙을 추가할 수 없어요")
    items = _evidence_items(old)
    if evidence_id is None:
        if any(e.evidence_id == body.evidence_id for e in items):
            raise RefundError("evidence_id_exists", "이미 사용한 증빙 ID예요")
        if any(
            e.evidence_hash == body.evidence_hash and not e.withdrawn
            for r in p.receipts
            if r.status is not ReceiptStatus.REVERSED
            for e in _evidence_items(r)
        ):
            raise RefundError("duplicate_evidence", "이미 등록된 증빙이에요")
        items.append(
            ReceiptEvidence(
                evidence_id=body.evidence_id,
                evidence_ref=body.evidence_ref,
                evidence_hash=body.evidence_hash,
            )
        )
        reason = "증빙 추가"
    else:
        selected = next((e for e in items if e.evidence_id == evidence_id), None)
        if selected is None:
            raise RefundError("not_found", "증빙을 찾지 못했어요")
        if selected.withdrawn:
            raise RefundError("already_withdrawn", "이미 철회된 증빙이에요")
        items = [
            e.model_copy(update={"withdrawn": True}) if e.evidence_id == evidence_id else e
            for e in items
        ]
        reason = body.reason
    valid = [e for e in items if not e.withdrawn]
    new = RefundReceipt.model_validate(
        {
            **old.model_dump(),
            "evidence_items": [e.model_dump() for e in items],
            "evidence_ref": valid[0].evidence_ref if valid else None,
            "evidence_hash": valid[0].evidence_hash if valid else None,
            "status": ReceiptStatus.CONFIRMED if valid else ReceiptStatus.PENDING,
        }
    )
    receipts = [new if r.receipt_id == receipt_id else r for r in p.receipts]
    p2 = _replace(
        p, receipts=receipts, receipt_version=p.receipt_version + 1, status=RefundStatus.ACTIVE
    )
    if (
        p2.amount is not None
        and p2.confirmed_received() >= p2.amount
        and not any(r.status is ReceiptStatus.PENDING for r in receipts)
    ):
        p2 = _replace(p2, status=RefundStatus.COMPLETED)
    led.promises[refund_id] = p2
    _invalidate_followups(led, refund_id)
    if p.status is RefundStatus.COMPLETED and p2.status is RefundStatus.ACTIVE:
        led.seen_keys.discard(refund_check_key(p2))
        led.asked_cycles.discard(_cycle(p2))
    led.receipt_corrections.append(
        {
            "refund_id": refund_id,
            "receipt_id": receipt_id,
            "evidence_id": evidence_id,
            "reason": reason,
            "before": old.model_dump(mode="json"),
            "at": at.isoformat(),
            "receipt_version": p2.receipt_version,
        }
    )
    return _view(led, p2)


def _reverse_receipt(led, refund_id, receipt_id, body, at):
    p = _get(led, refund_id)
    if p.status not in (RefundStatus.ACTIVE, RefundStatus.COMPLETED):
        raise RefundError("not_active", "진행 중이거나 완료된 약속만 정정할 수 있어요")
    if p.receipt_version != body.expected_receipt_version:
        raise RefundError(
            "stale_receipts", "수령 내역이 바뀌었어요", receipt_version=p.receipt_version
        )
    old = next((r for r in p.receipts if r.receipt_id == receipt_id), None)
    if old is None:
        raise RefundError("not_found", "수령 내역이 없어요")
    if old.status is ReceiptStatus.REVERSED:
        raise RefundError("already_reversed", "이미 취소된 수령 내역이에요")
    receipts = [
        r.model_copy(update={"status": ReceiptStatus.REVERSED}) if r.receipt_id == receipt_id else r
        for r in p.receipts
    ]
    active = _replace(
        p, receipts=receipts, receipt_version=p.receipt_version + 1, status=RefundStatus.ACTIVE
    )
    if (
        active.amount is not None
        and active.confirmed_received() >= active.amount
        and not any(r.status is ReceiptStatus.PENDING for r in receipts)
    ):
        active = _replace(active, status=RefundStatus.COMPLETED)
    led.promises[refund_id] = active
    _invalidate_followups(led, refund_id)
    if p.status is RefundStatus.COMPLETED and active.status is RefundStatus.ACTIVE:
        led.seen_keys.discard(refund_check_key(active))
        led.asked_cycles.discard(_cycle(active))
    led.receipt_corrections.append(
        {
            "refund_id": refund_id,
            "receipt_id": receipt_id,
            "reason": body.reason,
            "before": old.model_dump(mode="json"),
            "at": at.isoformat(),
            "receipt_version": active.receipt_version,
        }
    )
    return _view(led, active)


def answer(
    repo: RefundRepository,
    owner: str,
    refund_id: str,
    body: AnswerIn,
    *,
    now: Clock = system_clock,
    idempotency_key: str | None = None,
) -> Outcome:
    return _run(
        repo,
        owner,
        idempotency_key,
        ("answer", refund_id, body),
        Outcome,
        lambda led: _answer(led, refund_id, body, now()),
    )


def check(
    repo: RefundRepository,
    owner: str,
    body: CheckIn,
    *,
    now: Clock = system_clock,
    idempotency_key: str | None = None,
) -> CheckOut:
    return _run(
        repo,
        owner,
        idempotency_key,
        ("check", "", body),
        CheckOut,
        lambda led: _check(led, body, now),
    )


def list_refunds(repo: RefundRepository, owner: str) -> list[RefundView]:
    led = repo.read(owner)
    return [_view(led, p) for p in sorted(led.promises.values(), key=lambda p: p.refund_id)]


def get_refund(repo: RefundRepository, owner: str, refund_id: str) -> RefundDetail:
    led = repo.read(owner)
    p = _get(led, refund_id)
    return RefundDetail(
        **_view(led, p).model_dump(), cases=[c for c in led.cases if c.refund_id == refund_id]
    )


def save_schedule(repo, owner, refund_id, body, *, now=system_clock, idempotency_key=None):
    return _run(
        repo,
        owner,
        idempotency_key,
        ("save_schedule", refund_id, body),
        RefundView,
        lambda led: _save_schedule(led, refund_id, body, now()),
    )


def _save_schedule(led, refund_id, body: SaveScheduleIn, at):
    p = _get(led, refund_id)
    if p.status not in (RefundStatus.ACTIVE, RefundStatus.COMPLETED):
        raise RefundError("not_active", "확인된 환불 약속에서 분할 일정을 등록해 주세요")
    _require_version(p, body.expected_terms_version)
    if body.expected_original_amount is not None and body.expected_original_amount != p.amount:
        raise RefundError("original_amount_conflict", "기록된 환불액과 입력한 기존 금액이 달라요")
    if refund_id in led.pending_terms:
        raise RefundError("correction_pending", "정정 조건부터 확인해 주세요")
    old = led.schedules.get(refund_id)
    if old and old.allocations and not body.allow_unlink_allocations:
        raise RefundError("schedule_has_receipts", "기존 회차 연결 해제를 확인해 주세요")
    if old:
        led.schedule_history.setdefault(refund_id, []).append(old)
    original_amount = p.amount
    p = _apply_terms(
        led,
        p,
        due_on=body.installments[-1].due_on,
        due_basis=DueBasis.EXPLICIT_DATE,
        amount=body.agreed_total,
        source_ref=None,
        at=at,
    )
    if (
        p.amount is not None
        and p.confirmed_received() >= p.amount
        and any(r.status is ReceiptStatus.CONFIRMED for r in p.receipts)
        and not any(r.status is ReceiptStatus.PENDING for r in p.receipts)
    ):
        p = _replace(p, status=RefundStatus.COMPLETED)
        led.promises[refund_id] = p
    led.schedules[refund_id] = SavedSchedule(
        refund_id=refund_id,
        original_amount=original_amount,
        agreed_total=body.agreed_total,
        terms_version=p.terms_version,
        installments=body.installments,
        confirmed_at=at,
    )
    return _view(led, p)


def allocate_receipt(
    repo, owner, refund_id, installment_id, body, *, now=system_clock, idempotency_key=None
):
    return _run(
        repo,
        owner,
        idempotency_key,
        ("allocate_receipt", refund_id + "/" + installment_id, body),
        RefundView,
        lambda led: _allocate_receipt(led, refund_id, installment_id, body, now()),
    )


def _allocate_receipt(led, refund_id, installment_id, body: AllocateReceiptIn, at):
    p = _get(led, refund_id)
    _require_version(p, body.expected_terms_version)
    if p.receipt_version != body.expected_receipt_version:
        raise RefundError("stale_receipts", "수령 내역이 바뀌었어요")
    plan = led.schedules.get(refund_id)
    if not plan or plan.terms_version != p.terms_version or refund_id in led.pending_terms:
        raise RefundError("stale_schedule", "최신 분할 일정을 확인해 주세요")
    item = next((i for i in plan.installments if i.installment_id == installment_id), None)
    receipt = next((r for r in p.receipts if r.receipt_id == body.receipt_id), None)
    if not item or not receipt:
        raise RefundError("not_found", "회차 또는 수령 내역을 찾지 못했어요")
    if receipt.status is not ReceiptStatus.CONFIRMED:
        raise RefundError("receipt_unverified", "확인된 수령만 회차에 연결해요")
    if body.receipt_id in plan.allocations:
        raise RefundError("receipt_already_allocated", "이미 회차에 연결된 수령이에요")
    reserved = sum(
        r.amount
        for r in p.receipts
        if r.status is not ReceiptStatus.REVERSED
        and plan.allocations.get(r.receipt_id) == installment_id
    )
    if reserved + receipt.amount > item.amount:
        raise RefundError("allocation_exceeds_installment", "이 수령액은 회차 잔액보다 커요")
    plan.allocations[body.receipt_id] = installment_id
    led.schedule_adjustments.append(
        {
            "refund_id": refund_id,
            "receipt_id": body.receipt_id,
            "installment_id": installment_id,
            "action": "linked",
            "at": at.isoformat(),
        }
    )
    return _view(led, p)


def unlink_receipt(
    repo, owner, refund_id, installment_id, body, *, now=system_clock, idempotency_key=None
):
    return _run(
        repo,
        owner,
        idempotency_key,
        ("unlink_receipt", refund_id + "/" + installment_id, body),
        RefundView,
        lambda led: _unlink_receipt(led, refund_id, installment_id, body, now()),
    )


def _unlink_receipt(led, refund_id, installment_id, body, at):
    p = _get(led, refund_id)
    _require_version(p, body.expected_terms_version)
    if p.receipt_version != body.expected_receipt_version:
        raise RefundError("stale_receipts", "수령 내역이 바뀌었어요")
    plan = led.schedules.get(refund_id)
    if not plan or plan.terms_version != p.terms_version or refund_id in led.pending_terms:
        raise RefundError("stale_schedule", "최신 분할 일정을 확인해 주세요")
    if plan.allocations.get(body.receipt_id) != installment_id:
        raise RefundError("not_found", "이 회차에 연결된 수령 기록이 없어요")
    del plan.allocations[body.receipt_id]
    led.schedule_adjustments.append(
        {
            "refund_id": refund_id,
            "receipt_id": body.receipt_id,
            "installment_id": installment_id,
            "action": "unlinked",
            "at": at.isoformat(),
        }
    )
    return _view(led, p)


def _schedule_view(led, p):
    plan = led.schedules.get(p.refund_id)
    if not plan:
        return None
    stale = plan.terms_version != p.terms_version or p.refund_id in led.pending_terms
    today = system_clock().date()
    rows = []
    for item in plan.installments:
        assigned = [
            r for r in p.receipts if plan.allocations.get(r.receipt_id) == item.installment_id
        ]
        received = sum(r.amount for r in assigned if r.status is ReceiptStatus.CONFIRMED)
        if stale:
            status = "review_required"
        elif received >= item.amount:
            status = "paid"
        elif received:
            status = "partial_overdue" if item.due_on < today else "partial"
        elif item.due_on < today:
            status = "overdue"
        else:
            status = "scheduled"
        rows.append(
            {
                **item.model_dump(mode="json"),
                "received": received,
                "remaining": max(item.amount - received, 0),
                "status": status,
                "receipt_ids": [r.receipt_id for r in assigned],
            }
        )
    return {
        **plan.model_dump(mode="json"),
        "stale": stale,
        "as_of": today.isoformat(),
        "installments": rows,
    }


# ── 멱등 · 공통 ─────────────────────────────────────────────
def _hash(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


def _run(repo, owner, key, what, model, fn):
    """Idempotency-Key가 같고 요청 지문도 같으면 처음 응답을 그대로. 지문이 다르면 409."""
    op, target, body = what
    fingerprint = _hash([op, target, body.model_dump(mode="json")])
    with repo.unit(owner) as led:
        if key is not None and key in led.idempotency:
            seen_fp, response = led.idempotency[key]
            if seen_fp != fingerprint:
                raise RefundError(
                    "idempotency_key_reused", "같은 Idempotency-Key로 다른 요청이 왔어요"
                )
            return model.model_validate(response)
        out = fn(led)
        if key is not None:
            led.idempotency[key] = (fingerprint, out.model_dump(mode="json"))
        return out


def _get(led: OwnerLedger, refund_id: str) -> RefundPromise:
    """다른 사용자의 약속은 이 사용자의 원장에 없으므로 존재 여부도 드러나지 않는다 (404)."""
    p = led.promises.get(refund_id)
    if p is None:
        raise RefundError("not_found", f"환불 약속 없음: {refund_id}")
    return p


def _replace(p: RefundPromise, **update) -> RefundPromise:
    """전 필드를 다시 검증한다 (model_copy는 검증을 건너뛴다)."""
    return RefundPromise.model_validate({**p.model_dump(), **update})


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _cycle(p: RefundPromise) -> str:
    return f"{p.refund_id}|{p.due_on}|t{p.terms_version}"


def _view(led: OwnerLedger, p: RefundPromise) -> RefundView:
    rid = p.refund_id
    cases = [c for c in led.cases if c.refund_id == rid and c.reasons != [R.DUPLICATE_EVENT]]
    pref = led.preferences.get(rid)
    ordered_replies = [led.replies[ref] for ref in p.source_refs if ref in led.replies]
    ordered_replies += sorted(
        (r for r in led.replies.values() if r.refund_id == rid and r.reply_id not in p.source_refs),
        key=lambda r: (r.received_at, r.reply_id),
    )
    return RefundView(
        refund=p,
        confirmed_received=p.confirmed_received(),
        remaining=p.remaining(),
        pending_terms=led.pending_terms.get(rid),
        followups=[d for d in led.followups.values() if d.refund_id == rid],
        latest_case=cases[-1] if cases else None,
        replies=[
            ReplyView(
                reply_id=r.reply_id,
                message_date=r.candidate.message_date,
                reply_text=r.reply_text,
                due_quote=r.candidate.due_quote,
                amount_quote=r.candidate.amount_quote,
                corrects_reply_id=r.candidate.corrects_reply_id,
                received_at=r.received_at,
                conversation_context=r.conversation_context,
            )
            for r in ordered_replies
            if r.refund_id == rid
        ],
        terms_history=led.terms_history.get(rid, []),
        receipt_corrections=[c for c in led.receipt_corrections if c["refund_id"] == rid],
        schedule=_schedule_view(led, p),
        schedule_history=led.schedule_history.get(rid, []),
        schedule_adjustments=[a for a in led.schedule_adjustments if a["refund_id"] == rid],
        reminder_enabled=pref.reminder_enabled if pref else None,
        last_asked_at=led.last_asked.get(rid),
        unused_value=led.unused_values.get(rid),
        request_confirmed_at=led.request_confirmed_at.get(rid),
    )


def _event(
    led: OwnerLedger,
    p: RefundPromise,
    kind: EventKind,
    source_ref: str,
    payload: Schema,
    at: datetime,
) -> EventEnvelope:
    ev = EventEnvelope(
        event_id=_new_id("ev"),
        owner_id=p.owner_id,
        ref=AgreementRef(kind=AgreementKind.REFUND, ref_id=p.refund_id, owner_id=p.owner_id),
        kind=kind,
        source_kind=SourceKind.MANUAL,
        source_ref=source_ref,
        payload_hash=_hash(payload.model_dump(mode="json")),
        occurred_at=at,
        received_at=at,
        as_of=at,
        sequence=led.next_sequence(),
    )
    led.events.append(ev)
    return ev


def _judge(
    led: OwnerLedger,
    p: RefundPromise,
    event_id: str,
    facts: dict,
    at: datetime,
    *,
    summary: str,
    artifact_ids: tuple[str, ...] = (),
    extra_checklist=(),
) -> Outcome:
    """정책 판정 → RefundCase 기록 → 응답. 판정은 evaluate_refund만 한다."""
    d, reason = evaluate_refund(
        {"owner_id": p.owner_id, "authorized_owner_id": led.owner_id, **facts}
    )
    return _record(
        led,
        p,
        event_id,
        Decision(d),
        reason,
        at,
        summary=summary,
        artifact_ids=artifact_ids if d == "ACTION" else (),
        extra_checklist=extra_checklist,
    )


def _record(
    led, p, event_id, decision, reason, at, *, summary, artifact_ids=(), extra_checklist=()
) -> Outcome:
    checklist = [CHECKLIST[reason]] if reason in CHECKLIST else []
    checklist += [c for c in extra_checklist if c not in checklist]
    case = RefundCase(
        case_id=_new_id("rc"),
        event_id=event_id,
        refund_id=p.refund_id,
        decision=decision,
        reasons=[reason],
        summary=summary,
        checklist=checklist,
        artifact_ids=list(artifact_ids),
        created_at=at,
    )
    led.cases.append(case)
    current = led.promises.get(p.refund_id, p)
    return Outcome(decision=decision, reasons=[reason], case=case, refund=_view(led, current))


def _invalidate_followups(led: OwnerLedger, refund_id: str) -> None:
    for d_id, d in led.followups.items():
        if d.refund_id == refund_id and d.status is DraftStatus.PENDING_APPROVAL:
            led.followups[d_id] = d.model_copy(update={"status": DraftStatus.INVALIDATED})


def _apply_terms(
    led: OwnerLedger,
    p: RefundPromise,
    *,
    due_on,
    due_basis,
    amount,
    source_ref: str | None,
    at: datetime,
) -> RefundPromise:
    """조건 변경의 유일한 통로. terms_version+1 → 옛 tick 키 무효, 대기 초안 무효, 옛 조건 기록."""
    old_reply = next((r for r in reversed(p.source_refs) if r in led.replies), None)
    led.terms_history.setdefault(p.refund_id, []).append(
        TermsRecord(
            terms_version=p.terms_version,
            due_on=p.due_on,
            due_basis=p.due_basis,
            amount=p.amount,
            reply_id=old_reply,
            replaced_at=at,
        )
    )
    refs = p.source_refs + ([source_ref] if source_ref and source_ref not in p.source_refs else [])
    p = _replace(
        p,
        due_on=due_on,
        due_basis=due_basis,
        amount=amount,
        status=(
            RefundStatus.ACTIVE
            if p.status is RefundStatus.COMPLETED
            and (amount is None or p.confirmed_received() < amount)
            else p.status
        ),
        terms_version=p.terms_version + 1,
        source_refs=refs,
    )
    led.promises[p.refund_id] = p
    led.pending_terms.pop(p.refund_id, None)
    _invalidate_followups(led, p.refund_id)
    return p


def _require_version(p: RefundPromise, expected: int) -> None:
    if expected != p.terms_version:
        raise RefundError(
            "stale_terms",
            "보던 조건이 바뀌었어요. 다시 불러와 확인해 주세요",
            terms_version=p.terms_version,
        )


# ── 답변 접수 ───────────────────────────────────────────────
def _submit_reply(led: OwnerLedger, case_id: str, body: ReplyIn, at: datetime) -> Outcome:
    c = body.candidate
    for quote in (c.due_quote, c.amount_quote):
        if quote and quote not in body.reply_text:  # 원문에 없는 인용은 버린다
            raise RefundError("quote_not_in_reply", "인용이 답변 원문에 없어요", quote=quote)

    payload_hash = _hash({"reply": body.model_dump(mode="json"), "case_id": case_id})
    prev = led.replies.get(c.reply_id)
    if prev is not None:
        if prev.payload_hash != payload_hash:
            raise RefundError(
                "reply_conflict", "같은 reply_id로 다른 내용이 왔어요", refund_id=prev.refund_id
            )
        p = led.promises[prev.refund_id]
        ev = _event(led, p, EventKind.REFUND_REPLY, c.reply_id, body, at)
        return _judge(
            led,
            p,
            ev.event_id,
            {"kind": "refund_reply", "exact_duplicate": True},
            at,
            summary="같은 답변을 다시 받았어요. 바뀐 것은 없어요",
        )

    due_on, basis = resolve_due(c.due_quote, c.message_date)
    amount = parse_amount(c.amount_quote)  # 서버가 읽은 금액만 약속에 들어간다
    mismatch = c.amount is not None and amount is not None and c.amount != amount

    if c.corrects_reply_id is not None:
        return _submit_correction(led, body, payload_hash, due_on, basis, amount, mismatch, at)

    open_ = [
        p
        for p in led.promises.values()
        if p.origin_case_id == case_id
        and p.status in (RefundStatus.PENDING_REVIEW, RefundStatus.ACTIVE)
    ]
    if open_:
        raise RefundError(
            "promise_exists",
            "이 사건에 이미 추적 중인 환불 약속이 있어요. "
            "정정이면 candidate.corrects_reply_id를 채워 주세요",
            refund_id=open_[0].refund_id,
        )

    p = RefundPromise(
        refund_id=_new_id("rf"),
        owner_id=led.owner_id,
        origin_case_id=case_id,
        pass_id=body.pass_id,
        counterparty_ref=body.counterparty_ref,
        request_confirmed=body.request_confirmed,
        amount=amount,
        due_on=due_on,
        due_basis=basis,
        terms_version=1,
        status=RefundStatus.PENDING_REVIEW,
        source_refs=[c.reply_id],
    )
    led.promises[p.refund_id] = p
    if body.unused_value is not None:
        led.unused_values[p.refund_id] = body.unused_value
    if body.request_confirmed:
        led.request_confirmed_at[p.refund_id] = at
    led.replies[c.reply_id] = StoredReply(
        reply_id=c.reply_id,
        refund_id=p.refund_id,
        payload_hash=payload_hash,
        reply_text=body.reply_text,
        candidate=c,
        received_at=at,
        conversation_context=body.conversation_context,
    )
    ev = _event(led, p, EventKind.REFUND_REPLY, c.reply_id, body, at)
    facts = {
        "kind": "refund_reply",
        "request_confirmed": body.request_confirmed,
        "due_basis": basis,
        "amount": amount,
        "unused_value": body.unused_value,
        "amount_mismatch": mismatch,
    }
    extra = [] if amount is not None else [CHECKLIST[R.AMOUNT_UNKNOWN]]
    when = f"{due_on}까지" if due_on else "날짜 미정"
    how_much = f"{amount:,}원" if amount is not None else "금액 미정"
    return _judge(
        led,
        p,
        ev.event_id,
        facts,
        at,
        extra_checklist=extra,
        summary=f"업체 답변에서 환불 약속 후보를 찾았어요: {when} {how_much}",
    )


def _submit_correction(led, body, payload_hash, due_on, basis, amount, mismatch, at) -> Outcome:
    c = body.candidate
    target = led.replies.get(c.corrects_reply_id)
    if target is None:
        raise RefundError(
            "correction_target_not_found", "정정할 이전 답변이 없어요", reply_id=c.corrects_reply_id
        )
    p = led.promises[target.refund_id]
    if p.status in (RefundStatus.COMPLETED, RefundStatus.CANCELLED):
        raise RefundError("closed", "이미 끝난 환불 약속이에요", status=p.status.value)
    if c.due_quote is None:  # 날짜 언급이 없는 정정 = 날짜는 그대로
        due_on, basis = p.due_on, p.due_basis
    new_amount = amount if amount is not None else p.amount

    led.replies[c.reply_id] = StoredReply(
        reply_id=c.reply_id,
        refund_id=p.refund_id,
        payload_hash=payload_hash,
        reply_text=body.reply_text,
        candidate=c,
        received_at=at,
        conversation_context=body.conversation_context,
    )
    ev = _event(led, p, EventKind.REFUND_REPLY, c.reply_id, body, at)
    facts = {
        "kind": "refund_reply",
        "corrects_previous": True,
        "due_basis": basis,
        "amount_mismatch": mismatch,
    }
    d, _ = evaluate_refund({"owner_id": p.owner_id, "authorized_owner_id": led.owner_id, **facts})
    if d == "ACTION":
        if p.status is RefundStatus.PENDING_REVIEW:  # 아직 확인 전 → 후보 조건을 바로 바꾼다
            p = _apply_terms(
                led,
                p,
                due_on=due_on,
                due_basis=basis,
                amount=new_amount,
                source_ref=c.reply_id,
                at=at,
            )
        else:  # 예정 중 → 사용자가 confirm해야 반영. 그 사이 옛 기한 초안은 쓰지 않게 무효
            led.pending_terms[p.refund_id] = PendingTerms(
                reply_id=c.reply_id,
                due_on=due_on,
                due_basis=basis,
                amount=new_amount,
                received_at=at,
            )
            _invalidate_followups(led, p.refund_id)
    return _judge(
        led,
        p,
        ev.event_id,
        facts,
        at,
        summary=f"업체가 환불 조건을 정정했어요: {due_on or '날짜 미정'}",
    )


# ── 사용자 확인 ─────────────────────────────────────────────
def _confirm(led: OwnerLedger, refund_id: str, body: ConfirmIn, at: datetime) -> RefundView:
    p = _get(led, refund_id)
    if p.status is RefundStatus.CANCELLED or (
        p.status is RefundStatus.COMPLETED and p.refund_id not in led.pending_terms
    ):
        raise RefundError("not_confirmable", "이미 끝난 환불 약속이에요", status=p.status.value)
    _require_version(p, body.expected_terms_version)

    if p.status is RefundStatus.PENDING_REVIEW:
        requested = p.request_confirmed or body.request_confirmed is True
        if not requested:
            raise RefundError(
                "request_unconfirmed", "업체에 실제로 요청했는지 확인해야 예정으로 올릴 수 있어요"
            )
        if body.due_on is None or body.due_on == p.due_on:  # 같은 날짜를 다시 보내도 근거는 유지
            due_on, basis = p.due_on, p.due_basis
        else:
            due_on, basis = body.due_on, DueBasis.EXPLICIT_DATE
        if due_on is None:
            raise RefundError("due_required", "기한이 정해지지 않았어요. due_on을 보내 주세요")
        p = _replace(
            p,
            request_confirmed=True,
            due_on=due_on,
            due_basis=basis,
            amount=body.amount or p.amount,
            status=RefundStatus.ACTIVE,
        )
        led.promises[p.refund_id] = p
        led.request_confirmed_at.setdefault(p.refund_id, at)
    else:  # ACTIVE
        if body.due_on is not None or body.amount is not None:
            raise RefundError(
                "invalid_override", "예정 중인 약속의 기한은 answer(due_changed)로 바꿔요"
            )
        pending = led.pending_terms.get(p.refund_id)
        if pending is not None:
            p = _apply_terms(
                led,
                p,
                due_on=pending.due_on,
                due_basis=pending.due_basis,
                amount=pending.amount,
                source_ref=pending.reply_id,
                at=at,
            )
            if (
                p.amount is not None
                and p.confirmed_received() >= p.amount
                and any(r.status is ReceiptStatus.CONFIRMED for r in p.receipts)
                and not any(r.status is ReceiptStatus.PENDING for r in p.receipts)
            ):
                p = _replace(p, status=RefundStatus.COMPLETED)
                led.promises[p.refund_id] = p
        # 대기 정정이 없으면 아무것도 바뀌지 않는다 (두 번 눌러도 같은 결과)

    if body.reminder_enabled is not None:
        prev = led.preferences.get(p.refund_id)
        led.preferences[p.refund_id] = Preference(
            ref=AgreementRef(kind=AgreementKind.REFUND, ref_id=p.refund_id, owner_id=p.owner_id),
            version=(prev.version + 1) if prev else 1,
            reminder_enabled=body.reminder_enabled,
            reminder_days=0 if body.reminder_enabled else None,
            confirmed_at=at,
            updated_at=at,
        )
    return _view(led, p)


# ── 수령 ───────────────────────────────────────────────────
def _add_receipt(led: OwnerLedger, p: RefundPromise, body: ReceiptIn, at: datetime) -> Outcome:
    if p.refund_id in led.pending_terms:
        raise RefundError("correction_pending", "정정된 조건부터 확인해 주세요")
    if p.status in (RefundStatus.PENDING_REVIEW, RefundStatus.CANCELLED):
        raise RefundError(
            "not_active", "예정(active)인 약속에만 수령을 기록해요", status=p.status.value
        )
    ev = _event(led, p, EventKind.REFUND_RECEIPT, body.receipt_id, body, at)
    base = {"kind": "refund_receipt", "status": p.status, "amount": p.amount}
    if p.status is RefundStatus.COMPLETED:
        return _judge(led, p, ev.event_id, base, at, summary="이미 다 받은 환불이에요")

    existing = next((r for r in p.receipts if r.receipt_id == body.receipt_id), None)
    has_evidence = body.evidence_hash is not None
    dup_evidence = has_evidence and any(
        e.evidence_hash == body.evidence_hash and not e.withdrawn
        for r in p.receipts
        if r.receipt_id != body.receipt_id and r.status is not ReceiptStatus.REVERSED
        for e in _evidence_items(r)
    )

    if existing is not None:
        if existing.status is ReceiptStatus.REVERSED:
            raise RefundError("receipt_reversed", "취소된 수령 ID는 다시 사용할 수 없어요")
        if existing.evidence_items and existing.status is ReceiptStatus.PENDING and has_evidence:
            raise RefundError("use_evidence_endpoint", "증빙 추가 기능으로 다시 첨부해 주세요")
        if (existing.amount, existing.on) != (body.amount, body.on) or (
            existing.status is ReceiptStatus.CONFIRMED
            and has_evidence
            and existing.evidence_hash != body.evidence_hash
        ):
            raise RefundError(
                "receipt_conflict",
                "같은 receipt_id로 다른 내용이 왔어요",
                receipt_id=body.receipt_id,
            )
        if existing.status is ReceiptStatus.CONFIRMED or not has_evidence:
            return _judge(
                led,
                p,
                ev.event_id,
                {**base, "exact_duplicate": True},
                at,
                summary="같은 수령 기록을 다시 받았어요. 바뀐 것은 없어요",
            )
    if dup_evidence:  # 다른 수령 ID로 같은 증빙 (S17-F)
        return _judge(
            led,
            p,
            ev.event_id,
            {**base, "duplicate_evidence": True},
            at,
            summary="이미 반영한 증빙이에요. 받은 금액에 다시 더하지 않았어요",
        )

    receipt = RefundReceipt(
        receipt_id=body.receipt_id,
        amount=body.amount,
        on=body.on,
        evidence_ref=body.evidence_ref,
        evidence_hash=body.evidence_hash,
        status=ReceiptStatus.CONFIRMED if has_evidence else ReceiptStatus.PENDING,
    )
    others = [r for r in p.receipts if r.receipt_id != body.receipt_id]  # 대기 → 확인 승격
    p = _replace(p, receipts=[*others, receipt], receipt_version=p.receipt_version + 1)
    led.promises[p.refund_id] = p
    return _settle(led, p, receipt, ev.event_id, at)


def _settle(
    led: OwnerLedger, p: RefundPromise, receipt: RefundReceipt, event_id: str, at: datetime
) -> Outcome:
    """완료(completed)를 만드는 유일한 함수."""
    received = p.confirmed_received()
    facts = {
        "kind": "refund_receipt",
        "status": p.status,
        "amount": p.amount,
        "evidence_verified": receipt.status is ReceiptStatus.CONFIRMED,
        "confirmed_received": received,
    }
    d, reason = evaluate_refund(
        {"owner_id": p.owner_id, "authorized_owner_id": led.owner_id, **facts}
    )
    if reason is R.FULLY_RECEIVED:
        if any(r.status is ReceiptStatus.PENDING for r in p.receipts):  # 다른 수령이 증빙 대기
            return _record(
                led,
                p,
                event_id,
                Decision.HOLD,
                R.RECEIPT_UNVERIFIED,
                at,
                summary="받은 금액은 채웠지만 증빙 확인 전 수령이 남아 있어요",
            )
        p = _replace(p, status=RefundStatus.COMPLETED)
        led.promises[p.refund_id] = p
        led.pending_terms.pop(p.refund_id, None)
        _invalidate_followups(led, p.refund_id)
        summary = f"환불 {p.amount:,}원을 모두 받았어요"
    elif reason is R.PARTIAL_RECEIPT:
        summary = f"{received:,}원 받았어요. 남은 {p.remaining():,}원을 계속 챙길게요"
    elif reason is R.RECEIPT_UNVERIFIED:
        summary = f"{receipt.amount:,}원 받았다고 기록했어요. 증빙을 올리면 반영할게요"
    else:
        summary = f"확인된 수령 {received:,}원. 약속 금액을 몰라 완료는 보류해요"
    return _record(led, p, event_id, Decision(d), reason, at, summary=summary)


# ── 받았어요 / 아직이에요 / 기한 바뀜 ───────────────────────────
def _answer(led: OwnerLedger, refund_id: str, body: AnswerIn, at: datetime) -> Outcome:
    p = _get(led, refund_id)
    if p.refund_id in led.pending_terms:
        raise RefundError("correction_pending", "정정된 조건부터 확인해 주세요")
    if p.status in (RefundStatus.PENDING_REVIEW, RefundStatus.CANCELLED):
        raise RefundError(
            "not_active", "예정(active)인 약속에만 답할 수 있어요", status=p.status.value
        )
    event_id = _new_id("answer")  # 사용자 답변은 EventKind에 없다 → 봉투 없이 판정만 기록
    if p.status is RefundStatus.COMPLETED:
        return _record(
            led,
            p,
            event_id,
            Decision.SILENT,
            R.ALREADY_COMPLETED,
            at,
            summary="이미 다 받은 환불이에요",
        )
    _require_version(p, body.expected_terms_version)

    if body.answer is AnswerChoice.RECEIVED:
        if body.receipt is not None:
            return _add_receipt(led, p, body.receipt, at)
        return _judge(
            led,
            p,
            event_id,
            {"kind": "refund_receipt", "status": p.status, "evidence_verified": False},
            at,
            summary="받았다고 하셨어요. 증빙을 올리면 받은 금액에 반영할게요",
        )

    if body.answer is AnswerChoice.NOT_RECEIVED:
        pending = [
            d
            for d in led.followups.values()
            if d.refund_id == p.refund_id
            and d.terms_version == p.terms_version
            and d.status is DraftStatus.PENDING_APPROVAL
        ]
        if pending:
            return _judge(
                led,
                p,
                event_id,
                {"kind": "user_answer_not_received", "exact_duplicate": True},
                at,
                summary="이미 준비한 후속 문의 초안이 있어요",
            )
        draft = FollowupDraft(
            draft_id=_new_id("fd"),
            refund_id=p.refund_id,
            terms_version=p.terms_version,
            body=_followup_body(p),
            created_at=at,
        )
        led.followups[draft.draft_id] = draft
        return _judge(
            led,
            p,
            event_id,
            {"kind": "user_answer_not_received", "status": p.status},
            at,
            artifact_ids=(draft.draft_id,),
            summary="아직 못 받으셨군요. 업체에 보낼 후속 문의 초안을 준비했어요",
        )

    # DUE_CHANGED: 사용자가 직접 알려 준 새 기한
    facts = {
        "kind": "refund_reply",
        "corrects_previous": True,
        "due_basis": DueBasis.EXPLICIT_DATE if body.new_due_on else DueBasis.UNRESOLVED,
    }
    if body.new_due_on is not None:
        p = _apply_terms(
            led,
            p,
            due_on=body.new_due_on,
            due_basis=DueBasis.EXPLICIT_DATE,
            amount=p.amount,
            source_ref=None,
            at=at,
        )
    return _judge(
        led,
        p,
        event_id,
        facts,
        at,
        summary=f"기한이 바뀌었어요: {body.new_due_on or '새 날짜 미정'}",
    )


def _followup_body(p: RefundPromise) -> str:
    """서버 템플릿. 금액·날짜는 약속 기록에서만 가져온다 (모델이 쓰지 않음)."""
    amount = f"{p.amount:,}원" if p.amount is not None else "환불금"
    return (
        f"안녕하세요. {p.due_on}까지 돌려주시기로 한 {amount}이 아직 입금되지 않았습니다. "
        "입금 예정일을 다시 알려 주시면 감사하겠습니다."
    )


# ── D+1 수령 확인 tick ──────────────────────────────────────
def _check(led: OwnerLedger, body: CheckIn, now: Clock) -> CheckOut:
    events = check_refund_deadlines(
        (p for p in led.promises.values() if p.refund_id not in led.pending_terms),
        body.as_of,
        led.seen_keys,
        led.next_sequence,
        replay_id=body.replay_id,
        now=now,
    )
    outcomes = []
    for ev in events:
        led.events.append(ev)
        p = led.promises[ev.ref.ref_id]
        tick_version = int(ev.source_ref.rsplit(":t", 1)[1])
        pref = led.preferences.get(p.refund_id)
        cycle = _cycle(p)
        facts = {
            "kind": "deadline",
            "status": p.status,
            "terms_version": p.terms_version,
            "tick_terms_version": tick_version,
            "asked_this_cycle": cycle in led.asked_cycles,
            "reminder_enabled": pref.reminder_enabled if pref else None,
        }
        out = _judge(
            led,
            p,
            ev.event_id,
            facts,
            ev.received_at,
            summary=f"환불 예정일({p.due_on}) 다음 날, 수령 확인 시점이에요",
        )
        if out.decision is Decision.ACTION:
            led.asked_cycles.add(cycle)
            led.last_asked[p.refund_id] = body.as_of
            out = out.model_copy(update={"refund": _view(led, p)})
        outcomes.append(out)
    return CheckOut(events=events, outcomes=outcomes)
