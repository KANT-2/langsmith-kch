"""사건 · 이용권 · 처리 기록 · 모의 발송함 조회."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.schemas import Case, Draft, OutboxItem, Pass, Record

from .deps import Store

router = APIRouter(prefix="/api", tags=["cases"])


@router.get("/passes", response_model=list[Pass])
def list_passes(store: Store) -> list[Pass]:
    return list(store.passes.values())


@router.get(
    "/cases/{case_id}",
    response_model=Case,
    responses={202: {"description": '처리 중 {"status": "running"}'}, 500: {}},
)
def get_case(case_id: str, store: Store):
    """처리 중이면 202 {"status":"running"}. 폴링은 2초마다, 200이 오면 멈춘다."""
    if case_id in store.cases:
        return store.cases[case_id]
    status, detail = store.runs.get(case_id, (None, ""))
    if status == "running":
        return JSONResponse({"status": "running", "case_id": case_id}, status_code=202)
    if status == "error":
        return JSONResponse({"status": "error", "detail": detail}, status_code=500)
    raise HTTPException(404, f"사건 없음: {case_id}")


@router.get("/cases/{case_id}/drafts", response_model=list[Draft])
def case_drafts(case_id: str, store: Store) -> list[Draft]:
    if case_id not in store.cases:
        raise HTTPException(404, f"사건 없음: {case_id}")
    return [store.drafts[i] for i in store.cases[case_id].draft_ids]


@router.get("/records", response_model=list[Record])
def records(store: Store, case_id: str | None = None):
    return [r for r in store.records if case_id is None or r.case_id == case_id]


@router.get("/outbox", response_model=list[OutboxItem])
def outbox(store: Store) -> list[OutboxItem]:
    return list(store.outbox.values())
