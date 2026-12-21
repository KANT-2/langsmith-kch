"""주간 브리핑 API (Wave 3 / 09).

GET /api/briefings/weekly?as_of=... — as_of가 속한 주(월~일, KST)의
기한 · 환불 진행 · 해결 건수 요약을 돌려준다.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.notifications import briefing as briefing_mod

from .deps import Store

router = APIRouter(prefix="/api/briefings", tags=["briefings"])


@router.get("/weekly")
def weekly_briefing(
    store: Store,
    as_of: Annotated[AwareDatetime | None, Query()] = None,
):
    return briefing_mod.weekly_briefing(store, as_of=as_of)
