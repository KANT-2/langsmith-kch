"""S17 환불 후속 추적 API (기획안 11-G 후보 경로). 문서: docs/refund-api.md

- owner는 세션 쿠키(kch_session)에서만 정한다. 본문에 owner_id 필드는 없다 (있으면 422)
- 다른 사용자의 약속은 404 (존재 여부도 드러내지 않음)
- 변경 요청은 Idempotency-Key 헤더를 받는다. 같은 키 + 같은 요청 → 처음 응답 그대로
- 오류 본문: {"error": 코드, "message": 설명, ...추가 필드}
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from . import service
from .models import (
    AnswerIn,
    CheckIn,
    CheckOut,
    ConfirmIn,
    Outcome,
    ReceiptIn,
    RefundDetail,
    RefundView,
    ReplyIn,
)
from .store import InMemoryRefundRepository, RefundRepository

SESSION_COOKIE = "kch_session"  # 팀 세션 격리(app/session.py)와 같은 이름
NO_SESSION = "세션이 없어요. 다시 시작해 주세요"
STATUS = {"not_found": 404, "quote_not_in_reply": 422, "invalid_override": 422}  # 나머지 409

_default_repo = InMemoryRefundRepository()


def get_repo() -> RefundRepository:
    return _default_repo


def get_clock() -> service.Clock:
    return service.system_clock


def get_owner(request: Request) -> str:
    """세션 → owner_id. 팀 세션 저장소가 합쳐지면 쿠키 값 대신 세션 조회 결과로 바꾼다."""
    owner = request.cookies.get(SESSION_COOKIE)
    if not owner:
        raise HTTPException(401, NO_SESSION)
    return owner


Owner = Annotated[str, Depends(get_owner)]
Repo = Annotated[RefundRepository, Depends(get_repo)]
ClockDep = Annotated[service.Clock, Depends(get_clock)]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)]

router = APIRouter(prefix="/api", tags=["refunds"])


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
