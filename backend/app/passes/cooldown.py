"""거절한 추천 7일 쿨다운 저장소 도우미 (문서 종류 'recommend_decline').

문서 ID = "{pass_id}|{condition}". 같은 이용권·조건의 거절은 한 문서로 최신 거절 시각을 유지한다.
"""

from datetime import datetime

from app.approval.store import InMemoryStore, now
from app.schemas import (
    Case,
    CooldownCondition,
    DeclineSource,
    RecommendationDecline,
    Route,
)
from app.schemas.cooldown import condition_from_notice_type, declined_until

DECLINE_DOC = "recommend_decline"


def _doc_id(pass_id: str, condition: CooldownCondition) -> str:
    return f"{pass_id}|{condition.value}"


def record_decline(
    store: InMemoryStore,
    pass_id: str,
    condition: CooldownCondition,
    *,
    at: datetime | None = None,
    route: Route | None = None,
    source: DeclineSource = DeclineSource.USER,
) -> RecommendationDecline:
    """거절 기록. declined_until = at + 7일."""
    at = at or now()
    until = declined_until(at)
    with store.lock:
        hit = store.get_doc(DECLINE_DOC, _doc_id(pass_id, condition))
        if hit is not None:
            prev = RecommendationDecline.model_validate(hit[1])
            if prev.declined_until > until:
                return prev  # 이미 더 늦게까지 막는 기록이 있으면 그대로 둔다 (시계 역행 대비)
            route = route or prev.route
        decline = RecommendationDecline(
            pass_id=pass_id,
            condition=condition,
            route=route,
            source=source,
            declined_at=at,
            declined_until=until,
        )
        store.put_doc(DECLINE_DOC, _doc_id(pass_id, condition), decline.model_dump(mode="json"))
    return decline


def list_declines(store: InMemoryStore, pass_id: str | None = None) -> list[RecommendationDecline]:
    out: list[RecommendationDecline] = []
    for _, _, body in store.list_docs(DECLINE_DOC):
        try:
            decline = RecommendationDecline.model_validate(body)
        except Exception:  # 깨진 문서는 무시 (다른 기록이 계속 돌도록)
            continue
        if pass_id is None or decline.pass_id == pass_id:
            out.append(decline)
    return out


def active_decline(
    store: InMemoryStore,
    pass_id: str,
    condition: CooldownCondition,
    as_of: datetime | None = None,
) -> RecommendationDecline | None:
    """as_of 시각에 아직 쿨다운 중인 기록. 없으면 None. 조건 '*' 기록은 모든 조건을 막는다."""
    as_of = as_of or now()
    active = [
        d
        for d in list_declines(store, pass_id)
        if d.condition in (condition, CooldownCondition.ANY) and as_of < d.declined_until
    ]
    return max(active, key=lambda d: d.declined_until, default=None)


def record_case_reject_decline(
    store: InMemoryStore,
    case: Case,
    route: Route | None,
    *,
    at: datetime | None = None,
) -> RecommendationDecline | None:
    """요청서 거절 → 사건의 공지 종류를 조건으로 쿨다운 기록. 추천이 없는 사건이면 None."""
    notice_type = case.classification.notice_type if case.classification is not None else None
    condition = condition_from_notice_type(notice_type)
    if condition is None:
        return None
    return record_decline(
        store,
        case.pass_id,
        condition,
        at=at or now(),
        route=route,
        source=DeclineSource.DRAFT_REJECT,
    )
