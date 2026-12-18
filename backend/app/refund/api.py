"""S17 환불 후속 추적 API (기획안 11-G 후보 경로). 문서: docs/refund-api.md

- owner는 서버가 만든 게스트 세션(app/session.py)에서만 정한다. 쿠키 kch_session의 세션 ID가
  app.state.sessions에 살아 있어야 하고, owner_id는 그 해시(owner_for). 지어낸 쿠키·만료 세션은 401.
  본문에 owner_id 필드는 없다 (있으면 422)
- 다른 사용자의 약속은 404 (존재 여부도 드러내지 않음)
- 변경 요청은 Idempotency-Key 헤더를 받는다. 같은 키 + 같은 요청 → 처음 응답 그대로
- 오류 본문: {"error": 코드, "message": 설명, ...추가 필드}
"""

import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.agents.refund_extract import extract_refund_reply
from app.api.deps import Store
from app.session import COOKIE, owner_for

from . import service
from .models import (
    AllocateReceiptIn,
    AnswerIn,
    CheckIn,
    CheckOut,
    ConfirmIn,
    ConversationCorrectionIn,
    ConversationIn,
    EvidenceIn,
    Outcome,
    PaymentPlanIn,
    ReceiptIn,
    RefundDetail,
    RefundView,
    ReplyIn,
    ReverseReceiptIn,
    SaveScheduleIn,
    WithdrawEvidenceIn,
)
from .store import PgRefundRepository, RefundRepository

NO_SESSION = "세션이 없거나 만료됐어요. POST /api/session으로 다시 시작해 주세요"
STATUS = {"not_found": 404, "quote_not_in_reply": 422, "invalid_override": 422}  # 나머지 409


def get_repo(request: Request) -> RefundRepository:
    """main.py가 app.state.refund_repo에 둔다 (세션 삭제 시 원장도 지우려고 같은 객체를 씀)."""
    return request.app.state.refund_repo


def get_clock() -> service.Clock:
    return service.system_clock


def get_owner(request: Request) -> str:
    """살아 있는 세션 → owner_id. 쿠키 값을 그대로 owner로 쓰지 않는다.

    registry.get()이 None인지만 본다 → 팀 브랜치 SessionRegistry(저장소를 돌려줌)와도 맞는다.
    """
    session_id = request.cookies.get(COOKIE)
    if request.app.state.sessions.get(session_id) is None:
        raise HTTPException(401, NO_SESSION)
    owner = owner_for(session_id)
    repo = request.app.state.refund_repo
    if isinstance(repo, PgRefundRepository):
        repo.bind(owner, session_id)
    return owner


Owner = Annotated[str, Depends(get_owner)]
Repo = Annotated[RefundRepository, Depends(get_repo)]
ClockDep = Annotated[service.Clock, Depends(get_clock)]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)]

router = APIRouter(prefix="/api", tags=["refunds"])


def _conversation_candidate(case_id: str, body: ConversationIn, store: Store):
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(404, "사건을 찾을 수 없어요")
    agreement = store.get_pass(case.pass_id)
    if agreement is None:
        raise HTTPException(404, "이용권을 찾을 수 없어요")
    result = extract_refund_reply(
        body.text,
        reply_id="conversation-" + uuid4().hex,
        message_date=body.message_date,
        mode="mock",
    )
    return case, agreement, result


@router.post("/cases/{case_id}/refund-conversation/preview")
def preview_conversation(case_id: str, body: ConversationIn, store: Store):
    """사용자가 제공한 글만 읽고 저장하지 않는다."""
    _, _, result = _conversation_candidate(case_id, body, store)
    c = result.candidate
    return {
        "amount": c.amount,
        "amount_quote": c.amount_quote,
        "due_on": result.due_on,
        "due_quote": c.due_quote,
        "partial": bool(re.search(r"먼저|일부|나머지|분할", body.text)),
        "needs_review": True,
        "found": bool(c.amount_quote or c.due_quote),
    }


@router.post("/cases/{case_id}/refund-conversation", status_code=202, response_model=Outcome)
def save_conversation(
    case_id: str,
    body: ConversationIn,
    store: Store,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
):
    """후보를 다시 추출해 검토 대기로 저장한다. 사용자 확인 전 활성화하지 않는다."""
    _, agreement, result = _conversation_candidate(case_id, body, store)
    c = result.candidate
    if not (c.amount_quote or c.due_quote or body.context is not None):
        raise HTTPException(422, "확인할 환불 금액이나 날짜를 찾지 못했어요")
    if (body.context and body.context.amount_scope != "total") or (
        body.context is None and re.search(r"먼저|일부|나머지|분할", body.text)
    ):
        c = c.model_copy(update={"amount": None, "amount_quote": None, "due_quote": None})
    reply = ReplyIn(
        reply_text=body.text,
        candidate=c,
        pass_id=agreement.pass_id,
        counterparty_ref=agreement.business.business_id,
        request_confirmed=False,
        conversation_context=body.context,
    )
    return _call(service.submit_reply, repo, owner, case_id, reply, now=clock, status_code=202)


def _call(fn, *args, status_code: int = 200, **kw):
    try:
        out = fn(*args, **kw)
    except service.RefundError as e:
        return JSONResponse(
            {"error": e.code, "message": e.message, **e.extra}, status_code=STATUS.get(e.code, 409)
        )
    return JSONResponse(out.model_dump(mode="json"), status_code=status_code)


@router.post("/cases/{case_id}/refund-replies", status_code=202, response_model=Outcome)
def submit_reply(
    case_id: str,
    body: ReplyIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    """업체 답변 원문 + 추출 후보 → 판정. 약속은 검토 대기(pending_review)로만 만든다."""
    return _call(
        service.submit_reply,
        repo,
        owner,
        case_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
        status_code=202,
    )


@router.post("/refunds/check", response_model=CheckOut)
def check(
    body: CheckIn, owner: Owner, repo: Repo, clock: ClockDep, idempotency_key: IdemKey = None
):
    """as_of 기준 D+1 수령 확인 tick. replay_id가 있으면 재생(실제 점검과 키가 따로)."""
    return _call(service.check, repo, owner, body, now=clock, idempotency_key=idempotency_key)


@router.get("/refunds", response_model=list[RefundView])
def list_refunds(owner: Owner, repo: Repo):
    return service.list_refunds(repo, owner)


@router.get("/refunds/{refund_id}", response_model=RefundDetail)
def get_refund(refund_id: str, owner: Owner, repo: Repo):
    return _call(service.get_refund, repo, owner, refund_id)


@router.post("/refunds/{refund_id}/payment-plan-review")
def payment_plan_review(refund_id: str, body: PaymentPlanIn, owner: Owner, repo: Repo):
    """제안을 검토할 근거 후보와 산술 차이를 표시한다. 원장은 바꾸지 않는다."""
    from .legal_retrieval import review_plan

    try:
        service.get_refund(repo, owner, refund_id)
    except service.RefundError as e:
        return JSONResponse(
            {"error": e.code, "message": e.message}, status_code=STATUS.get(e.code, 409)
        )
    return review_plan(body)


@router.post("/refunds/{refund_id}/schedule", response_model=RefundView)
def save_schedule(
    refund_id: str,
    body: SaveScheduleIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.save_schedule,
        repo,
        owner,
        refund_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/schedule/{installment_id}/receipts", response_model=RefundView)
def allocate_receipt(
    refund_id: str,
    installment_id: str,
    body: AllocateReceiptIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.allocate_receipt,
        repo,
        owner,
        refund_id,
        installment_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/refunds/{refund_id}/schedule/{installment_id}/receipts/unlink", response_model=RefundView
)
def unlink_receipt(
    refund_id: str,
    installment_id: str,
    body: AllocateReceiptIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.unlink_receipt,
        repo,
        owner,
        refund_id,
        installment_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/confirm", response_model=RefundView)
def confirm(
    refund_id: str,
    body: ConfirmIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.confirm, repo, owner, refund_id, body, now=clock, idempotency_key=idempotency_key
    )


@router.post("/refunds/{refund_id}/receipts", response_model=Outcome)
def add_receipt(
    refund_id: str,
    body: ReceiptIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.add_receipt,
        repo,
        owner,
        refund_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/receipts/{receipt_id}/reverse", response_model=RefundView)
def reverse_receipt(
    refund_id: str,
    receipt_id: str,
    body: ReverseReceiptIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.reverse_receipt,
        repo,
        owner,
        refund_id,
        receipt_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/receipts/{receipt_id}/evidence", response_model=RefundView)
def attach_evidence(
    refund_id: str,
    receipt_id: str,
    body: EvidenceIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.update_receipt_evidence,
        repo,
        owner,
        refund_id,
        receipt_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/refunds/{refund_id}/receipts/{receipt_id}/evidence/{evidence_id}/withdraw",
    response_model=RefundView,
)
def withdraw_evidence(
    refund_id: str,
    receipt_id: str,
    evidence_id: str,
    body: WithdrawEvidenceIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.update_receipt_evidence,
        repo,
        owner,
        refund_id,
        receipt_id,
        body,
        evidence_id=evidence_id,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/conversation-corrections", response_model=RefundView)
def correct_pending_conversation(
    refund_id: str,
    body: ConversationCorrectionIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.correct_pending_conversation,
        repo,
        owner,
        refund_id,
        body,
        now=clock,
        idempotency_key=idempotency_key,
    )


@router.post("/refunds/{refund_id}/answer", response_model=Outcome)
def answer(
    refund_id: str,
    body: AnswerIn,
    owner: Owner,
    repo: Repo,
    clock: ClockDep,
    idempotency_key: IdemKey = None,
):
    return _call(
        service.answer, repo, owner, refund_id, body, now=clock, idempotency_key=idempotency_key
    )
