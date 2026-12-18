"""요청서 조회 · 승인 · 거절 · 본문 수정.

오류 응답 (본문 {"error", "draft", ...}):
- 409 stale         버전이 바뀌어 무효. new_case_id / new_draft_id를 다시 불러온다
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
from pydantic import BaseModel, Field

from app.approval import service
from app.schemas import Draft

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
    if draft_id not in store.drafts:
        raise HTTPException(404, f"요청서 없음: {draft_id}")
    return store.drafts[draft_id]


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


@router.post("/{draft_id}/reject", response_model=Draft)
def reject(draft_id: str, store: Store):
    return _call(service.reject, store, draft_id)


@router.put("/{draft_id}", response_model=Draft, status_code=201)
def edit(draft_id: str, data: EditIn, store: Store):
    """본문을 고치면 검사 후 새 요청서(201). 옛 요청서는 superseded. 빈칸은 그대로 남는다."""
    return _call(service.edit, store, draft_id, data.body)


@router.post("/{draft_id}/info", response_model=Draft, status_code=201)
def fill_info(draft_id: str, data: InfoIn, store: Store):
    """필수 빈칸에 값을 넣는다. 형식 검사를 통과하면 새 요청서(201), 옛 요청서는 superseded."""
    items = [(x.label, x.value) for x in data.items]
    return _call(service.fill_info, store, draft_id, items)
