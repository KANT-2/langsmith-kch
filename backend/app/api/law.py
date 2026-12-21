"""법령 근거 조회 — 국가법령정보 API 우선, 실패하면 검증 코퍼스로 대체(표시).

- GET /api/law/article?law=할부거래에 관한 법률&article=제16조&as_of=2026-12-21
- GET /api/law/status → OC 설정 여부만 (값은 돌려주지 않음)
"""

from datetime import date

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.rag import law_api

router = APIRouter(prefix="/api/law", tags=["law"])


@router.get("/status")
def law_status():
    s = get_settings()
    return {
        "configured": bool(s.law_api_oc),
        "priority_laws": list(law_api.PRIORITY_LAWS),
        "corpus_laws": sorted(law_api.LOCAL_SOURCE_IDS),
    }


@router.get("/article")
def law_article(
    law: str = Query(min_length=2, max_length=80),
    article: str = Query(min_length=2, max_length=20, pattern=r"^제?\s*\d+\s*조(?:의\s*\d+)?"),
    as_of: date | None = None,
):
    out = law_api.fetch_article(
        law, article, as_of=as_of or date.today(), oc=get_settings().law_api_oc
    )
    if out["evidence"]["verification"] == "unavailable":
        return JSONResponse({**out, "error": "evidence_unavailable"}, status_code=404)
    return out
