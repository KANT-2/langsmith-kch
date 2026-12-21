"""거절한 추천 7일 쿨다운 API (떼돈_v1.5_PM반영.html S.memory).

- POST /api/passes/{pass_id}/declines
    {"condition": "closure|transfer|suspension|*", "route": "business", "at": "…"}
    추천 거절 기록. declined_until = 거절 시각 + 7일
- GET  /api/passes/{pass_id}/declines → 기록 목록
요청서 거절(POST /api/drafts/{id}/reject)도 같은 쿨다운을 자동으로 남긴다.
"""

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.approval.store import now
from app.passes.cooldown import list_declines, record_decline
from app.schemas import CooldownCondition, DeclineSource, RecommendationDecline, Route

from .deps import Store

router = APIRouter(prefix="/api", tags=["cooldowns"])


class DeclineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    condition: CooldownCondition  # 같은 조건 = 공지 종류. '*'는 모든 조건
    route: Route | None = None  # 거절한 요청서 경로 (기록용)
    at: AwareDatetime | None = None  # 거절 시각. 비우면 지금(KST)


def _pass_or_404(store, pass_id: str):
    p = store.get_pass(pass_id)
    if p is None:
        raise HTTPException(404, f"이용권 없음: {pass_id}")
    return p


@router.post("/passes/{pass_id}/declines", response_model=RecommendationDecline)
def post_decline(pass_id: str, body: DeclineIn, store: Store):
    """추천 거절 기록. 같은 이용권·조건이면 declined_until(7일 후)까지 다시 추천하지 않는다."""
    _pass_or_404(store, pass_id)
    return record_decline(
        store,
        pass_id,
        body.condition,
        at=body.at or now(),
        route=body.route,
        source=DeclineSource.USER,
    )


@router.get("/passes/{pass_id}/declines", response_model=list[RecommendationDecline])
def get_declines(pass_id: str, store: Store):
    _pass_or_404(store, pass_id)
    return list_declines(store, pass_id)
