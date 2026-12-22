"""공개 데이터 연동 API (G02).

  GET  /api/public-data/status               소스별 연결 상태 (connected | connection_pending)
  GET  /api/public-data/consumer-disputes    한국소비자원 소비자 피해구제 정보 (연결 대기 시 409)
  GET  /api/public-data/local/search         카카오 로컬 키워드 장소 검색 (연결 대기 시 409)
  POST /api/public-data/bizstatus/lookup     국세청 사업자등록 상태조회 (연결 대기 시 409)
  GET  /api/public-data/audit                호출 감사 기록 (세션별 최신순)

키가 없는 소스는 409 connection_pending 을 돌려준다. 가짜 응답으로 완료 처리하지 않는다.
"""

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings
from app.publicdata import service as pd

from .deps import Store

router = APIRouter(prefix="/api/public-data", tags=["publicdata"])


def _err(e: pd.PublicDataError) -> JSONResponse:
    headers = {}
    if e.extra.get("retry_after_s"):
        headers["Retry-After"] = str(e.extra["retry_after_s"])
    return JSONResponse(
        {"error": e.code, "detail": e.detail, **e.extra}, status_code=e.status, headers=headers
    )


class BizLookupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    biz_reg_no: str = Field(min_length=1, max_length=20)


@router.get("/status")
def public_data_status(request: Request):
    settings = getattr(request.app.state, "settings", None) or get_settings()
    return pd.get_status(settings)


@router.get("/consumer-disputes")
def consumer_disputes(
    store: Store,
    query: str = Query(default="", max_length=80),
    page: int = Query(default=1, ge=1, le=100),
    per_page: int = Query(default=10, ge=1, le=50),
):
    settings = get_settings()
    try:
        return pd.consumer_disputes(store, settings, query=query, page=page, per_page=per_page)
    except pd.PublicDataError as e:
        return _err(e)


@router.get("/local/search")
def local_search(
    store: Store,
    query: str = Query(min_length=1, max_length=50),
    size: int = Query(default=5, ge=1, le=15),
    page: int = Query(default=1, ge=1, le=45),
    x: str | None = Query(default=None, max_length=20),
    y: str | None = Query(default=None, max_length=20),
    radius: int | None = Query(default=None, ge=0, le=20000),
    category_group_code: str | None = Query(default=None, max_length=4),
):
    settings = get_settings()
    try:
        return pd.kakao_local_search(
            store,
            settings,
            query=query,
            size=size,
            page=page,
            x=x,
            y=y,
            radius=radius,
            category_group_code=category_group_code,
        )
    except pd.PublicDataError as e:
        return _err(e)


@router.post("/bizstatus/lookup")
def bizstatus_lookup(store: Store, body: BizLookupIn):
    settings = get_settings()
    try:
        return pd.lookup_nts_status(store, settings, body.biz_reg_no)
    except pd.PublicDataError as e:
        return _err(e)


@router.get("/audit")
def public_data_audit(store: Store, limit: int = Query(default=50, ge=1, le=200)):
    return {"items": pd.list_audit(store, limit=limit)}
