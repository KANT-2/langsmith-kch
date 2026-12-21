"""맡긴 일(목표) API — 작업 위임·지속 추적·재계획 (후속 고도화 04·05).

- POST /api/goals {case_id, idempotency_key?} → 201 새 목표 / 200 같은 사건의 진행 중 목표
- GET  /api/goals · GET /api/goals/{id}
- POST /api/goals/{id}/advance → 지금 다시 확인 (같은 관측이면 도구·모델을 다시 부르지 않음)
- POST /api/goals/{id}/pause · /resume · /cancel
세션(사용자) 저장소 안에서만 찾으므로 다른 사용자의 목표는 404.
승인·발송은 여기서 하지 않는다 (기존 /api/drafts/{id}/approve만).
"""

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from app.approval.store import now
from app.config import get_settings
from app.tasks import lifecycle as lc
from app.tasks.insights import compare, priority

from .deps import Store

router = APIRouter(prefix="/api", tags=["goals"])


class GoalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, max_length=80)
    start_paused: StrictBool = False
    idempotency_key: str | None = Field(default=None, max_length=80)


def _err(e: lc.GoalError) -> JSONResponse:
    return JSONResponse({"error": e.code, "detail": e.detail}, status_code=e.status)


def _model(request: Request):
    """하위 에이전트 검토용 모델. 테스트는 app.state.goal_agent_model, 운영은 키가 있을 때만."""
    injected = getattr(request.app.state, "goal_agent_model", None)
    if injected is not None:
        return injected
    from app.agents.main_agent import make_main_model

    s = get_settings()
    return make_main_model(s.openai_api_key, s.openai_model)


def _out(store, goal_id: str) -> dict:
    hit = lc.get_goal(store, goal_id)
    assert hit is not None
    return lc.view(hit[1], hit[0])


@router.post("/goals", status_code=201)
def create_goal(body: GoalIn, request: Request, store: Store):
    try:
        goal, created = lc.create_goal(
            store,
            body.case_id,
            now=now(),
            idempotency_key=body.idempotency_key,
            start_paused=body.start_paused,
        )
        if created and not body.start_paused:
            lc.advance(store, goal["goal_id"], now=now(), trigger="start", model=_model(request))
    except lc.GoalError as e:
        return _err(e)
    out = _out(store, goal["goal_id"])
    return out if created else JSONResponse(out, status_code=200)


@router.get("/goals")
def list_goals(store: Store):
    today = now().date()
    return sorted([lc.view(g) for g in lc.list_goals(store)], key=lambda g: priority(g, today))


@router.get("/goals/{goal_id}")
def get_goal(goal_id: str, store: Store):
    hit = lc.get_goal(store, goal_id)
    if hit is None:
        return JSONResponse(
            {"error": "goal_not_found", "detail": "맡긴 일을 찾지 못했어요"}, status_code=404
        )
    return lc.view(hit[1], hit[0])


@router.post("/goals/{goal_id}/advance")
def advance_goal(goal_id: str, request: Request, store: Store):
    try:
        hit = lc.get_goal(store, goal_id)
        needs_model = hit is not None and not hit[1]["steps"]
        lc.advance(store, goal_id, now=now(), model=_model(request) if needs_model else None)
    except lc.GoalError as e:
        return _err(e)
    return _out(store, goal_id)


@router.post("/goals/{goal_id}/pause")
def pause_goal(goal_id: str, store: Store):
    try:
        lc.set_paused(store, goal_id, True, now=now())
    except lc.GoalError as e:
        return _err(e)
    return _out(store, goal_id)


@router.post("/goals/{goal_id}/resume")
def resume_goal(goal_id: str, store: Store):
    try:
        lc.set_paused(store, goal_id, False, now=now())
        lc.advance(store, goal_id, now=now())
    except lc.GoalError as e:
        return _err(e)
    return _out(store, goal_id)


@router.post("/goals/{goal_id}/cancel")
def cancel_goal(goal_id: str, store: Store):
    try:
        lc.cancel(store, goal_id, now=now())
    except lc.GoalError as e:
        return _err(e)
    return _out(store, goal_id)


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: StrictInt
    confirmed: StrictBool
    read: StrictBool
    search: StrictBool
    prepare: StrictBool
    track: StrictBool
    notify: StrictBool
    retry: StrictBool
    until: date | None


@router.put("/goals/{goal_id}/limits")
def change_limits(goal_id: str, body: Limits, store: Store):
    if not body.confirmed:
        return JSONResponse({"error": "confirmation_required"}, status_code=422)
    try:
        lc.set_limits(
            store,
            goal_id,
            body.version,
            body.model_dump(mode="json", exclude={"version", "confirmed"}),
            now(),
        )
    except lc.GoalError as e:
        return _err(e)
    return _out(store, goal_id)


@router.get("/decision-lab")
def lab():
    return compare()
