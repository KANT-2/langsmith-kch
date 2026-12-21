"""Personal 기억 API (Wave 1 / 02a).

GET    /api/memories?scope=&pass_id=&confirmed=&usable=&tier=&kind=
POST   /api/memories        {scope, pass_id?, tier?, kind?, content, confirmed?/confirmed_at?}
PATCH  /api/memories/{id}   내용·scope·확인(confirmed=true) 등 부분 수정
DELETE /api/memories/{id}   즉시 삭제 (목록·판단 경로에서 곧바로 제외)

- M1 = 전역 기억(scope=global 기본), M2 = 이용권별 기억(scope=pass 기본)
- confirmed_at이 없는 기억은 목록에는 보이지만 판단(active_memories)에는 넘기지 않는다
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Response
from fastapi.responses import JSONResponse

from app.personal import service as personal

from .deps import Store

router = APIRouter(prefix="/api", tags=["memories"])


def _err(e: personal.PersonalError) -> JSONResponse:
    return JSONResponse({"error": e.code, "detail": e.detail, **e.extra}, status_code=e.status)


@router.get("/memories")
def list_memories(
    store: Store,
    scope: str | None = None,
    pass_id: str | None = None,
    confirmed: bool | None = None,
    usable: bool | None = None,
    tier: str | None = None,
    kind: str | None = None,
):
    items = personal.list_memories(
        store,
        scope=scope,
        pass_id=pass_id,
        confirmed=confirmed,
        usable=usable,
        tier=tier,
        kind=kind,
    )
    # active_for_judgment: 판단에 실제로 넘어갈 수 있는지 (확인 완료)를 함께 보여 준다
    return [
        {**m.model_dump(mode="json"), "active_for_judgment": m.confirmed_at is not None}
        for m in items
    ]


@router.post("/memories", status_code=201)
def create_memory(store: Store, payload: Annotated[dict[str, Any], Body()]):
    try:
        mem = personal.create_memory(store, payload)
    except personal.PersonalError as e:
        return _err(e)
    return {**mem.model_dump(mode="json"), "active_for_judgment": mem.confirmed_at is not None}


@router.patch("/memories/{memory_id}")
def update_memory(memory_id: str, store: Store, payload: Annotated[dict[str, Any], Body()]):
    try:
        mem = personal.update_memory(store, memory_id, payload)
    except personal.PersonalError as e:
        return _err(e)
    return {**mem.model_dump(mode="json"), "active_for_judgment": mem.confirmed_at is not None}


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: str, store: Store):
    try:
        personal.delete_memory(store, memory_id)
    except personal.PersonalError as e:
        return _err(e)
    return Response(status_code=204)
