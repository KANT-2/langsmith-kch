"""POST /api/bizstatus/scan — 공지 없이 사업자 상태 조회로 잠수 폐업·휴업을 먼저 감지한다.

요청 본문(선택): {"as_of": "2026-12-18", "pass_id": "pass-a"}
- as_of: 판단 기준 날짜. 비우면 오늘(KST)
- pass_id: 비우면 세션의 모든 이용권
응답: {"as_of", "checked", "created", "results": [...]}
"""

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.bizstatus.lookup import get_provider
from app.bizstatus.scan import scan_business_status

from .deps import Store

router = APIRouter(prefix="/api", tags=["bizstatus"])


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: date | None = None
    pass_id: str | None = None


@router.post("/bizstatus/scan")
def scan_business_status_endpoint(request: Request, store: Store, body: ScanIn | None = None):
    provider = getattr(request.app.state, "status_provider", None) or get_provider()
    as_of = body.as_of if body is not None and body.as_of is not None else None
    if as_of is None:
        as_of = getattr(request.app.state, "status_as_of", None)
    pass_id = body.pass_id if body is not None else None
    try:
        return scan_business_status(store, provider, as_of=as_of, pass_id=pass_id)
    except KeyError:
        raise HTTPException(404, f"이용권 없음: {pass_id}") from None
