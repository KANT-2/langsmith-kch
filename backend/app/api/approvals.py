"""요청서 조회 · 승인 · 거절 · 본문 수정.

오류 응답 (본문 {"error", "draft", ...}):
- 409 stale         버전이 바뀌어 무효. new_case_id / new_draft_id를 다시 불러온다.
                    reverify_issues에 바뀐 것(공지·계약·결제/이용 기록·목표·사건)을 문구로 준다.
                    둘 다 null이면 이어받은 요청서가 없다: 같은 공지를 다시 보내면 새로 준비한다
- 409 approval_expired  최종 검증(verified_at) 뒤 24시간(UTC 판정)이 지나 승인할 수 없다.
                    본문 수정·빈칸 채우기는 만료 뒤에도 되지만 유효기간을 늘리지 않는다.
                    자동 승인·자동 발송하지 않는다. expires_at(UTC)과 recover_url을 돌려준다.
                    복구는 POST /api/drafts/{id}/reverify — 다시 검증한 뒤 새 승인 버전을 만든다
- 409 approval_not_expired  아직 유효기간 안이라 복구할 필요가 없다 (expires_at UTC)
- 409 rejected      이미 거절한 요청서를 승인하려 함
- 409 already_sent  이미 모의 발송된 요청서를 거절하려 함
- 409 not_editable  발송·거절된 요청서를 고치려 함
- 409 busy          같은 이용권의 새 공지를 처리 중. retry_after_s 뒤 다시 (사건 SSE가 끝나면)
- 409 incomplete    근거 인용이 없거나, 인용이 원문 대조(validate_citations)를 통과하지 못했거나
                    승인을 막는 빈칸(missing_info: 필수 정보·근거 부족)이 남음.
                    citation_issues에 대조 실패 사유, info_issues에 채운 값 재검사 실패 사유.
                    선택 빈칸(optional_info)은 승인을 막지 않는다
                    (설정 ALLOW_INCOMPLETE_APPROVAL로 해제)
- 422 banned_words  쓰지 않는 말 (words), invalid_body 빈 본문·너무 김 (max_length)
- 422 invalid_info  빈칸 채우기 실패. errors = [{label, reason}] (하나라도 틀리면 아무것도 안 바뀜)
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.approval import service
from app.approval.store import now
from app.schemas import Draft, DraftStatus

from .deps import Store

router = APIRouter(prefix="/api/drafts", tags=["drafts"])

UNPROCESSABLE = {"banned_words", "invalid_body", "invalid_info"}


class EditIn(BaseModel):
    body: str


class InfoValueIn(BaseModel):
    label: str = Field(max_length=200)  # 요청서 missing_info에 있는 문구 그대로
    value: str = Field(max_length=500)  # 길이·형식은 서비스가 다시 검사


class InfoIn(BaseModel):
    items: list[InfoValueIn] = Field(min_length=1, max_length=20)


class SentIn(BaseModel):
    sent_at: AwareDatetime | None = None  # 사용자가 직접 보낸 시각. 비우면 지금


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: AwareDatetime | None = None  # 거절 시각. 비우면 지금. 거절한 추천 7일 쿨다운 기준


SENT_DOC = "draft_sent"


def _call(fn, store, draft_id: str, *args):
    try:
        return fn(store, draft_id, *args)
    except KeyError:
        raise HTTPException(404, f"요청서 없음: {draft_id}") from None
    except service.DraftError as e:
        return JSONResponse(
            {"error": e.code, "draft": e.draft.model_dump(mode="json"), **e.extra},
            status_code=422 if e.code in UNPROCESSABLE else 409,
        )


@router.get("/{draft_id}", response_model=Draft)
def get_draft(draft_id: str, store: Store) -> Draft:
    d = store.get_draft(draft_id)
    if d is None:
        raise HTTPException(404, f"요청서 없음: {draft_id}")
    return d


@router.post("/{draft_id}/sent")
def mark_sent(draft_id: str, store: Store, body: SentIn | None = None):
    """‘보냈어요’ — 사용자가 직접 보냈다고 알려 준 요청서. 7일 미답변 재확인에 쓴다.

    모의 발송(approve)과 따로 기록한다. 실제 발송은 하지 않는다.
    """
    with store.lock:
        d = store.get_draft(draft_id)
        if d is None:
            raise HTTPException(404, f"요청서 없음: {draft_id}")
        if d.status in (DraftStatus.REJECTED, DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED):
            return JSONResponse(
                {
                    "error": d.status.value,
                    "detail": "이미 끝난 요청서는 보냈어요로 기록할 수 없어요",
                },
                status_code=409,
            )
        hit = store.get_doc(SENT_DOC, draft_id)
        if hit is not None:
            return {"draft_id": draft_id, "sent_at": hit[1]["sent_at"], "recorded": True}
        at = body.sent_at if body is not None and body.sent_at is not None else now()
        store.put_doc(SENT_DOC, draft_id, {"draft_id": draft_id, "sent_at": at.isoformat()})
    return {"draft_id": draft_id, "sent_at": at.isoformat(), "recorded": True}


@router.post("/{draft_id}/approve", response_model=Draft)
def approve(draft_id: str, store: Store, request: Request):
    """보내는 값 없음. 두 번 눌러도 같은 결과, 모의 발송함 1건."""
    return _call(
        service.approve,
        store,
        draft_id,
        request.app.state.allow_incomplete,
        getattr(request.app.state, "evidence", None),
    )


@router.post("/{draft_id}/reverify", response_model=Draft, status_code=201)
def reverify(draft_id: str, store: Store, request: Request):
    """승인 유효기간(24시간)이 지난 요청서를 최신 상태로 다시 검증해 새 승인 버전으로 (EXEC-04)."""
    return _call(
        service.reverify,
        store,
        draft_id,
        request.app.state.allow_incomplete,
        getattr(request.app.state, "evidence", None),
    )


@router.post("/{draft_id}/reject", response_model=Draft)
def reject(draft_id: str, store: Store, body: RejectIn | None = None):
    """거절. 거절한 추천 7일 쿨다운(declined_until)을 같이 기록한다 (app/passes/cooldown.py)."""
    at = body.at if body is not None else None
    return _call(service.reject, store, draft_id, at)


@router.put("/{draft_id}", response_model=Draft, status_code=201)
def edit(draft_id: str, data: EditIn, store: Store):
    """본문을 고치면 검사 후 새 요청서(201). 옛 요청서는 superseded. 빈칸은 그대로 남는다."""
    return _call(service.edit, store, draft_id, data.body)


@router.post("/{draft_id}/info", response_model=Draft, status_code=201)
def fill_info(draft_id: str, data: InfoIn, store: Store):
    """필수 빈칸에 값을 넣는다. 형식 검사를 통과하면 새 요청서(201), 옛 요청서는 superseded."""
    items = [(x.label, x.value) for x in data.items]
    return _call(service.fill_info, store, draft_id, items)
