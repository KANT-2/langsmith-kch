"""H9 환불 예정일 경과 확인 — 환불 예정일 기록과 사용자 응답 (S17 · A12 · A13).

기획: 떼돈_v1.5_PM반영.html H9 (S17)
- "약속한 날이 지났어요. 계좌를 보지 않아요 · 미확인 ≠ 받지 못함 · 앱 안에서 여쭤봐요"
- 예정일이 지나도록 입금 확인 기록이 없으면 H9 확인 요청(알림 N28)을 만들고,
  사용자가 4가지 중 하나로 응답한다:
    received     → 네, 다 받았어요 (전체 해결 · 이후 SILENT · N30)
    partial      → 일부만 받았어요 (받은/남은 금액, settles_all=False, N29)
    not_received → 아직 못 받았어요 (A12 후속 조치 저장, 새 예정일 재등록 가능)
    later        → 잘 모르겠어요 · 나중에 (3일 뒤 재질문, snooze_until)
"""

from datetime import date
from enum import StrEnum

from pydantic import AwareDatetime, Field

from .common import Route, Schema, Won


class RefundCheckStatus(StrEnum):
    WAITING = "waiting"  # 응답 전 (예정일 전이거나 예정일이 지나 확인을 여쭤본 상태)
    RECEIVED = "received"  # 다 받았어요 → 해결 완료, 이후 SILENT
    PARTIAL = "partial"  # 일부만 받았어요 → 남은 금액 계속 챙김
    NOT_RECEIVED = "not_received"  # 아직 못 받았어요 → A12 후속 조치
    LATER = "later"  # 잘 모르겠어요 · 나중에 → snooze_until에 다시 질문
    SUPERSEDED = "superseded"  # 정정·대체된 사건의 예정일 → 더 이상 묻지 않음


class RefundCheckReply(StrEnum):
    """POST /api/cases/{case_id}/refund-check 의 응답 값 (H9 선택지 4개)."""

    RECEIVED = "received"
    PARTIAL = "partial"
    NOT_RECEIVED = "not_received"
    LATER = "later"


class RefundFollowUp(Schema):
    """A12 후속 조치 한 단계 (재요청 → 카드사 → 소비자 상담)."""

    step: int = Field(ge=1)
    kind: str  # 단계별 고유 ID: re_request | card_installment | card_dispute | consumer_agency
    code: str  # 화면 묶음 코드(A12/A13). 행동 ID가 아님
    title: str
    detail: str
    action: str  # 화면 버튼 문구
    available: bool = True


class InstallmentDispute(Schema):
    """A13 카드 할부 항변에 필요한 남은 할부 정보. 할부가 아니면 None."""

    months: int = Field(ge=2)
    paid_count: int = Field(ge=0)
    remaining_count: int = Field(ge=0)
    remaining_amount: Won | None = Field(default=None, ge=0)
    next_billing_on: date | None = None


class RefundResponseRecord(Schema):
    """이전 응답 이력. 새 예정일을 재등록해도 지난 응답을 남긴다."""

    response: RefundCheckReply
    at: AwareDatetime
    expected_refund_on: date | None = None
    received_amount: Won | None = Field(default=None, ge=0)  # 이번 응답에서 받은 금액 (회차별)
    remaining_amount: Won | None = Field(default=None, ge=0)  # 이 응답 뒤 남은 금액
    received_total: Won | None = Field(default=None, ge=0)  # 이 응답까지 받은 누적 금액
    snooze_until: date | None = None
    request_id: str | None = None  # 이 응답을 보낸 화면의 요청 id (같은 입금 두 번 기록 방지)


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
    responded_at: AwareDatetime | None = None  # 마지막으로 사용자가 응답한 시각
    next_steps: list[str] = []  # '아직 못 받았어요' 후속 조치 요약 (A12, 하위 호환)
    next_steps_detail: list[RefundFollowUp] = []  # A12/A13 구조화된 후속 조치
    installment_dispute: InstallmentDispute | None = None  # A13 남은 할부 정보
    # 최초 예상 환불액 (계약 기준 남은 수업 금액). 새 예정일을 다시 잡아도 바꾸지 않는다
    expected_refund_amount: Won | None = Field(default=None, ge=0)
    received_amount: Won | None = Field(default=None, ge=0)  # 지금까지 받은 누적 금액
    remaining_amount: Won | None = Field(default=None, ge=0)  # 최초 예상액 − 누적 수령액
    snooze_until: date | None = None  # '나중에' 3일 유예가 끝나는 날
    reask_count: int = Field(default=0, ge=0)  # '나중에' 이후 다시 물어본 횟수
    history: list[RefundResponseRecord] = []  # 지난 응답 이력 (새 예정일 등록 뒤에도 남음)
    # 서버 계산 진행률(0~100). RECEIVED면 100, 그 외에는 최초 예상액과 누적 수령액이
    # 모두 알려진 경우에만 floor(누적 수령액 / 최초 예상액 * 100). 모르면 None (0으로 채우지 않음)
    progress_pct: int | None = Field(default=None, ge=0, le=100)
    # 다음에 앱이 확인할 날: WAITING(예정일 전 일부 수령 포함)이면 expected_refund_on,
    # LATER면 snooze_until, 그 외 None
    next_check_on: date | None = None
