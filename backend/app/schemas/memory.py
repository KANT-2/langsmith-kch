"""Personal 기억(M1/M2). 판단에 쓰는 기억은 확인된 것만이다 (confirmed_at != None).

- scope=global: 사용자 전체에 적용되는 기억 (말투·기본 목표 등) → 기본 M1
- scope=pass: 이용권 하나에 묶인 기억 → 기본 M2
- AI가 추출한 기억은 confirmed_at=None으로 저장하고, 사용자가 확인한 뒤에만 판단에 반영한다
- 삭제하면 저장소에서 바로 지운다 (GET·판단 경로 모두 즉시 제외)
"""

from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, Field, model_validator

from .common import Schema


class MemoryScope(StrEnum):
    GLOBAL = "global"
    PASS = "pass"


class MemoryTier(StrEnum):
    M1 = "M1"
    M2 = "M2"


class Memory(Schema):
    memory_id: str
    owner_id: str
    tier: MemoryTier = MemoryTier.M1
    scope: MemoryScope = MemoryScope.GLOBAL
    pass_id: str | None = None
    kind: str = Field(default="fact", min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=2000)
    confirmed_at: AwareDatetime | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    source: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _check_scope(self) -> "Memory":
        if self.scope is MemoryScope.PASS and not self.pass_id:
            raise ValueError("scope=pass 기억에는 pass_id가 필요합니다")
        if self.scope is MemoryScope.GLOBAL and self.pass_id:
            raise ValueError("scope=global 기억에는 pass_id를 넣지 않습니다")
        return self


def coerce_datetime(value: object) -> datetime:
    """JSON 문서에서 시각을 읽을 때 쓴다. 시간대가 없는 값은 받지 않는다."""
    if isinstance(value, datetime):
        return value
    from datetime import datetime as dt

    return dt.fromisoformat(str(value))
