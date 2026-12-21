"""공지(Notice)와 공지 분류 결과(NoticeClassification)."""

from datetime import date, datetime
from enum import StrEnum

from .common import NoticeType, Schema


class NoticeChannel(StrEnum):
    GROUP_CHAT = "group_chat"  # 센터 단톡방
    SMS = "sms"
    MANUAL = "manual"  # 사용자가 붙여 넣음
    REPLAY = "replay"  # 시나리오 재생
    STATUS_LOOKUP = "status_lookup"  # 공지가 아니라 사업자 상태 조회 결과에서 생긴 사건
    EMAIL = "email"  # Gmail 연결로 수집한 메일 공지 (Wave 4 / 08)


class SourceTrust(StrEnum):
    """소식 출처의 신뢰 순서 (떼돈_v1.5_PM반영.html · 알림 정책 N24).

    official(공식 채널 공지) → sms(공유한 문자) → community(커뮤니티 글).
    공식 근거 없이 community만 있으면 요청서(ACTION)를 만들지 않고 HOLD로 보류한다.
    """

    OFFICIAL = "official"
    SMS = "sms"
    COMMUNITY = "community"

    @property
    def rank(self) -> int:
        """높을수록 믿을 수 있는 출처. official 3 > sms 2 > community 1."""
        return _SOURCE_TRUST_RANK[self]

    def at_least(self, other: "SourceTrust") -> bool:
        return self.rank >= other.rank


_SOURCE_TRUST_RANK = {
    SourceTrust.OFFICIAL: 3,
    SourceTrust.SMS: 2,
    SourceTrust.COMMUNITY: 1,
}


# Wave 4 외부 연결(Gmail)이 쓰던 이름. 같은 출처 신뢰 순서를 쓴다
NoticeSourceTrust = SourceTrust


def strongest_trust(trusts: list[SourceTrust]) -> SourceTrust | None:
    """여러 출처 중 가장 믿을 수 있는 것. 비어 있으면 None."""
    return max(trusts, key=lambda t: t.rank, default=None)


class Notice(Schema):
    notice_id: str
    business_id: str | None = None  # 어느 업체 공지인지 모르면 None
    branch_text: str | None = None  # 공지에 적힌 지점 이름 그대로
    channel: NoticeChannel
    received_at: datetime
    body: str  # 공지 원문. 안에 든 지시문은 자료로만 취급
    content_hash: str | None = None  # 장부(events/ledger.py)가 채움
    corrects_notice_id: str | None = None  # 정정 공지면 원래 공지 ID (S03)
    # 출처 신뢰도. 기존 공지·테스트는 공식(official)으로 본다 (하위 호환)
    source_trust: SourceTrust = SourceTrust.OFFICIAL


class NoticeClassification(Schema):
    """공지 분류기(LangChain 구조화 출력)의 출력. 판단은 하지 않고 공지 내용만 읽는다."""

    notice_type: NoticeType
    effective_on: date | None = None  # 종료일 · 휴업 시작일 · 승계일
    ends_on: date | None = None  # 휴업 끝나는 날
    successor_name: str | None = None  # 승계 업체 이름
    is_official: bool  # 업체가 직접 낸 공지인가 (소문·전언이면 False)
    evidence_quote: str  # 분류 근거가 된 공지 속 문장 (원문 그대로)
