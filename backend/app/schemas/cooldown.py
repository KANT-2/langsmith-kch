"""거절한 추천 7일 쿨다운 (떼돈_v1.5_PM반영.html S.memory).

- S.memory: "거절한 추천 · 같은 조건이면 다시 권하지 않기 · 7일"
  (예: 1/19 거절 → 1/27 환불 추천을 다시 보내지 않음)
- 요청서 거절(POST /api/drafts/{id}/reject) 또는 추천 거절(POST /api/passes/{id}/declines)을
  기록한다
- 같은 이용권·같은 조건(공지 종류: closure/transfer/suspension)이면 declined_until(7일 후)까지
  다시 추천·알림을 만들지 않는다. 7일이 지나면 다시 허용
- 다른 조건(새로운 위험, 예: 휴업 뒤 운영 종료)은 막지 않는다
"""

from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import AwareDatetime

from .common import NoticeType, Route, Schema

COOLDOWN_DAYS = 7


class CooldownCondition(StrEnum):
    """같은 조건 = 같은 종류의 사건(공지 분류). '*'는 모든 조건."""

    CLOSURE = "closure"
    TRANSFER = "transfer"
    SUSPENSION = "suspension"
    ANY = "*"


class DeclineSource(StrEnum):
    DRAFT_REJECT = "draft_reject"  # 요청서 거절
    USER = "user"  # 추천 거절


class RecommendationDecline(Schema):
    """거절한 추천 1건. 같은 이용권·조건이면 한 문서(최신 거절로 갱신)."""

    pass_id: str
    condition: CooldownCondition
    route: Route | None = None  # 거절한 요청서 경로 (기록용)
    source: DeclineSource = DeclineSource.USER
    declined_at: AwareDatetime
    # declined_at + 7일. 이 시각 전에는 같은 조건의 추천을 다시 만들지 않는다
    declined_until: AwareDatetime


def declined_until(declined_at: datetime) -> datetime:
    """거절 시각 + 7일."""
    return declined_at + timedelta(days=COOLDOWN_DAYS)


def condition_from_notice_type(notice_type: NoticeType | None) -> CooldownCondition | None:
    """공지 종류 → 쿨다운 조건. 추천(요청서)이 생기지 않는 종류·미분류는 None."""
    if notice_type in (NoticeType.CLOSURE, NoticeType.TRANSFER, NoticeType.SUSPENSION):
        return CooldownCondition(notice_type.value)
    return None
