"""공통 이벤트 장부의 한 줄(EventEnvelope). 기획안 v1.3 10 · 11-A · 11-D.

공지(Notice)는 지금 형식 그대로 저장하고, 봉투는 source_ref로 그것을 가리킨다.
차용 대화·상대 응답·기한 도래·상환도 같은 봉투로 들어온다.
owner_id와 sequence는 서버가 부여한다. sequence는 사용자별 접수 순서라
늦게 끝난 옛 이벤트가 새 이벤트를 덮지 못하게 하는 기준이 된다 (리뷰 004의 notice_seq 일반화).
"""

from enum import StrEnum

from pydantic import AwareDatetime, Field, model_validator

from .common import Schema
from .personal import AgreementKind, AgreementRef


class EventKind(StrEnum):
    NOTICE = "notice"  # 선결제 공지 (source_ref = notice_id)
    LOAN_MESSAGE = "loan_message"  # 차용 대화·변경 요청 (사용자가 고른 부분만)
    LOAN_RESPONSE = "loan_response"  # 가상 상대 B의 응답 (source_ref = response_id)
    DEADLINE = "deadline"  # 상환 기한 도래 (기한 재생 포함)
    REPAYMENT = "repayment"  # 상환 기록·증빙 (source_ref = repayment_id)
    # 선결제 이용권 기한 (app/events/prepay_deadline.py)
    PREPAY_DEADLINE = "prepay_deadline"  # 카드 할부 다음 청구일 D-3 · D-0
    PREPAY_FOLLOWUP = "prepay_followup"  # 요청서 발송 후 7일 미답변 재확인
    # H9 환불 예정일 경과 확인 (app/events/refund_check.py)
    PREPAY_REFUND_CHECK = "prepay_refund_check"  # 예정일 경과 + 입금 미확인 → 받으셨나요?
    PASS_EXPIRY = "pass_expiry"  # 이용권 유효기간 도래 (능동 스캔, Wave 2)


# 이용권(Pass)에만 붙는 이벤트. 차용 이벤트(상환 기한 DEADLINE 포함)는 이용권에 붙지 않는다
PASS_EVENT_KINDS = frozenset(
    {
        EventKind.NOTICE,
        EventKind.PREPAY_DEADLINE,
        EventKind.PREPAY_FOLLOWUP,
        EventKind.PREPAY_REFUND_CHECK,
        EventKind.PASS_EXPIRY,
    }
)


class SourceKind(StrEnum):
    MANUAL = "manual"  # 사용자가 직접 입력
    REPLAY = "replay"  # 시연·평가용 재생 (replay_id 필수)
    INTERNAL = "internal"  # 서버가 만든 이벤트 (기한 tick, 상대 응답 저장 등)


class EventEnvelope(Schema):
    event_id: str
    owner_id: str
    ref: AgreementRef
    kind: EventKind
    source_kind: SourceKind
    source_ref: str  # 원본 ID (notice_id, response_id, repayment_id, 대화 조각 ID)
    payload_hash: str  # 원본 내용 해시. 같은 owner·약속에서 같으면 정확 중복
    occurred_at: AwareDatetime  # 일이 실제로 생긴 시각 (공지 게시, 대화 시각)
    received_at: AwareDatetime  # 서버가 받은 시각
    as_of: AwareDatetime  # 판단 기준 시각 (재생이면 가상 시각)
    sequence: int = Field(ge=1)
    replay_id: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "EventEnvelope":
        if self.ref.owner_id != self.owner_id:
            raise ValueError("이벤트 owner와 약속 owner가 다름")
        if self.ref.kind is AgreementKind.PASS and self.kind not in PASS_EVENT_KINDS:
            raise ValueError(f"{self.kind} 이벤트는 {self.ref.kind} 약속에 붙을 수 없음")
        if self.ref.kind is AgreementKind.LOAN and self.kind in PASS_EVENT_KINDS:
            raise ValueError(f"{self.kind} 이벤트는 {self.ref.kind} 약속에 붙을 수 없음")
        if (self.source_kind is SourceKind.REPLAY) != (self.replay_id is not None):
            raise ValueError("replay_id는 재생 이벤트에만, 그리고 반드시 있어야 함")
        return self
