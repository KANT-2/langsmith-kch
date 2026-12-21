"""H9 환불 예정일 경과 확인 — 환불 예정일 기록과 사용자 응답.

기획: 떼돈_v1.5_PM반영.html H9 (S17)
- "약속한 날이 지났어요. 계좌를 보지 않아요 · 미확인 ≠ 받지 못함 · 앱 안에서 여쭤봐요"
- 예정일이 지나도록 입금 확인 기록이 없으면 H9 확인 요청(알림 N28)을 만들고,
  사용자가 받았어요(해결 완료 · 이후 SILENT) / 아직 못 받았어요(후속 조치 A12)로 응답한다
"""

from datetime import date
from enum import StrEnum

from pydantic import AwareDatetime

from .common import Route, Schema


class RefundCheckStatus(StrEnum):
    WAITING = "waiting"  # 응답 전 (예정일 전이거나 예정일이 지나 확인을 여쭤본 상태)
    RECEIVED = "received"  # 받았어요 → 해결 완료, 이후 SILENT
    PARTIAL = "partial"
    NOT_RECEIVED = "not_received"  # 아직 못 받았어요 → 후속 조치


class RefundCheckReply(StrEnum):
    """POST /api/cases/{case_id}/refund-check 의 응답 값."""

    RECEIVED = "received"
    SNOOZE = "snooze"
    NOT_RECEIVED = "not_received"


class RefundCheck(Schema):
    """사건 하나의 환불 예정일과 H9 확인 상태."""

    case_id: str
    pass_id: str
    expected_refund_on: date  # 약속한 환불 예정일
    route: Route = Route.BUSINESS  # '받았어요' 해결 기록에 남길 경로
    status: RefundCheckStatus = RefundCheckStatus.WAITING
    created_at: AwareDatetime
    updated_at: AwareDatetime
    checked_event_id: str | None = None  # 예정일 경과로 만든 H9 확인 요청 이벤트
    checked_on: date | None = None  # 확인 요청을 만든 as_of 날짜
    checked_at: AwareDatetime | None = None  # 확인 요청(알림) 만든 시각
    responded_at: AwareDatetime | None = None  # 사용자가 응답한 시각
    snoozed_until: AwareDatetime | None = None
    next_steps: list[str] = []  # '아직 못 받았어요' 후속 조치 (A12)
