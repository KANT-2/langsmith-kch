"""이용권(Pass) 선호 API (Wave 1 / 02a) — PR #49 prepay-deadlines가 읽는 pass_pref 저장 경로.

GET /api/passes/{pass_id}/preference → 저장된 Preference (없으면 version=0 기본값)
PUT /api/passes/{pass_id}/preference → reminder_enabled·reminder_days·quiet_hours·tone·goal 저장
  - `reminder` 단축값 d3/d0/off도 받는다
  - 저장하면 PersonalProfile.preferences에도 같은 선호를 맞춘다
  - expected_version을 보내면 다를 때 409 stale
"""

from datetime import date
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.approval.store import VersionConflict
from app.personal import service as personal
from app.schemas import Goal, Tone

from .deps import Store

router = APIRouter(prefix="/api", tags=["preferences"])


class PassPreferenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reminder: str | None = None  # d3 | d0 | off | None(미설정)
    reminder_enabled: bool | None = None
    reminder_days: int | None = None
    quiet_hours: dict[str, Any] | None = None
    tone: Tone | None = None
    goal: Goal | None = None
    required_by: date | None = None
    expected_version: int | None = Field(default=None, ge=0)
    confirmed_at: AwareDatetime | None = None


def _err(e: personal.PersonalError) -> JSONResponse:
    return JSONResponse({"error": e.code, "detail": e.detail, **e.extra}, status_code=e.status)


@router.get("/passes/{pass_id}/preference")
def get_preference(pass_id: str, store: Store):
    try:
        return personal.get_pass_preference(store, pass_id)
    except personal.PersonalError as e:
        return _err(e)


@router.put("/passes/{pass_id}/preference")
def put_preference(pass_id: str, body: PassPreferenceIn, store: Store):
    updates = body.model_dump(exclude_unset=True)
    # reminder_days는 0/3만 (None 허용) — 명시적으로 null이면 검증을 건너뛴다
    if updates.get("reminder_days") not in (None, 0, 3):
        return JSONResponse(
            {"error": "invalid_preference", "detail": "reminder_days는 0 또는 3이어야 해요"},
            status_code=422,
        )
    try:
        return personal.set_pass_preference(store, pass_id, updates)
    except VersionConflict as e:
        return JSONResponse(
            {
                "error": "stale",
                "detail": "이용권 선호가 그새 바뀌었어요. 최신 내용을 확인해 주세요",
                "current_version": e.current,
                "latest": personal.get_pass_preference(store, pass_id),
            },
            status_code=409,
        )
    except personal.PersonalError as e:
        return _err(e)
