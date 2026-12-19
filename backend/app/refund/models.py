"""S17 API 입출력 모델과 사용자별 저장 기록. 모두 Schema(extra=forbid).

owner_id는 어떤 입력 모델에도 없다. 서버가 세션(쿠키)에서 정한다.
금액은 Won(int, 원). 모델이 준 숫자는 RefundReplyCandidate.amount로만 들어오고,
서버는 그것을 원문 인용을 다시 읽은 값과 대조하는 데만 쓴다.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas import Decision, DraftStatus, EventEnvelope, Preference
from app.schemas.common import Schema, Won
from app.schemas.refund import (
    DueBasis,
    RefundCase,
    RefundPromise,
    RefundReasonCode,
    RefundReplyCandidate,
)


class ConversationContext(Schema):
    amount_scope: Literal["total", "partial", "unknown"] = "unknown"
    agreed_total: Won | None = Field(default=None, gt=0)
    due_on: date | None = None
    payment_status: Literal["received", "not_received", "unknown"] = "unknown"
    request_status: Literal["requested", "not_requested", "unknown"] = "unknown"


class ConversationIn(Schema):
    text: str = Field(min_length=1, max_length=5_000)
    message_date: date
    context: ConversationContext | None = None


class ConversationCorrectionIn(Schema):
    text: str = Field(min_length=1, max_length=5_000)
    message_date: date
    corrects_reply_id: str = Field(min_length=1, max_length=128)
    expected_terms_version: int = Field(ge=1)
    proposed_amount: Won | None = Field(default=None, gt=0)
    proposed_due_on: date | None = None


# ── 입력 ────────────────────────────────────────────────────
class ReplyIn(Schema):
    """업체 답변 원문 + 추출 후보. 후보의 인용은 원문에 그대로 있어야 한다."""

    reply_text: str = Field(min_length=1, max_length=5_000)
    candidate: RefundReplyCandidate
    pass_id: str
    counterparty_ref: str
    request_confirmed: bool = False  # 사용자가 "실제로 업체에 요청했어요"를 눌렀는지
    # S01 Case.money.unused_value. 사건 저장소와 연결되면 서버가 조회한다 (지금은 임시 입력)
    unused_value: Won | None = Field(default=None, gt=0)
    conversation_context: ConversationContext | None = None


class ConfirmIn(Schema):
    """사용자 확인. 보던 조건 버전이 바뀌었으면 409 stale_terms."""

    expected_terms_version: int = Field(ge=1)
    request_confirmed: bool | None = None  # 검토 대기 중일 때 "실제로 요청했어요"
    due_on: date | None = None  # 날짜가 모호했던 답변(HOLD)을 사용자가 직접 정함
    amount: Won | None = Field(default=None, gt=0)  # 금액을 모르거나 충돌했을 때 사용자가 정함
    reminder_enabled: bool | None = None  # 수령 확인 알림. False면 D+1 tick이 SILENT


class ReceiptIn(Schema):
    """수령 기록. evidence_ref + evidence_hash가 있으면 증빙 확인, 없으면 대기(합산 안 함).

    같은 receipt_id를 증빙과 함께 다시 보내면 대기 → 확인으로 올라간다.
    """

    receipt_id: str
    amount: Won = Field(gt=0)
    on: date
    evidence_ref: str | None = None
    evidence_hash: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "ReceiptIn":
        if (self.evidence_ref is None) != (self.evidence_hash is None):
            raise ValueError("evidence_ref와 evidence_hash는 둘 다 채우거나 둘 다 비움")
        return self


class ReverseReceiptIn(Schema):
    expected_receipt_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class EvidenceIn(Schema):
    evidence_id: str = Field(min_length=1, max_length=128)
    evidence_ref: str = Field(min_length=1, max_length=512)
    evidence_hash: str = Field(min_length=1, max_length=256)
    expected_receipt_version: int = Field(ge=1)


class WithdrawEvidenceIn(Schema):
    expected_receipt_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class PaymentPlanIn(Schema):
    as_of: date
    question: str = Field(min_length=1, max_length=1_000)
    original_amount: Won | None = Field(default=None, gt=0)
    offered_total: Won | None = Field(default=None, gt=0)
    installments: list[Won] = Field(default_factory=list, max_length=120)
    installment_dates: list[date] = Field(default_factory=list, max_length=120)
    cash_amount: Won | None = Field(default=None, ge=0)
    noncash_value: Won | None = Field(default=None, ge=0)
    acceptance: Literal["accepted", "rejected", "unknown"] = "unknown"
    noncash_received: Literal["received", "not_received", "unknown"] = "unknown"

    @model_validator(mode="after")
    def positive_installments(self):
        if any(value <= 0 for value in self.installments):
            raise ValueError("회차 금액은 양수여야 합니다")
        if self.installment_dates and len(self.installment_dates) != len(self.installments):
            raise ValueError("회차별 날짜 수가 금액 수와 달라요")
        return self


class InstallmentInput(Schema):
    installment_id: str = Field(min_length=1, max_length=128)
    due_on: date
    amount: Won = Field(gt=0)


class SaveScheduleIn(Schema):
    expected_terms_version: int = Field(ge=1)
    expected_original_amount: Won | None = Field(default=None, gt=0)
    agreed_total: Won = Field(gt=0)
    installments: list[InstallmentInput] = Field(min_length=1, max_length=120)
    confirmed_by_user: bool
    allow_unlink_allocations: bool = False

    @model_validator(mode="after")
    def _check(self):
        if not self.confirmed_by_user:
            raise ValueError("분할 약속을 사용자가 확인해야 합니다")
        if sum(item.amount for item in self.installments) != self.agreed_total:
            raise ValueError("회차 합계가 전체 약속액과 달라요")
        if len({item.installment_id for item in self.installments}) != len(self.installments):
            raise ValueError("회차 ID가 중복됐어요")
        if any(
            a.due_on > b.due_on
            for a, b in zip(self.installments, self.installments[1:], strict=False)
        ):
            raise ValueError("지급일을 날짜 순서로 입력해 주세요")
        return self


class AllocateReceiptIn(Schema):
    receipt_id: str = Field(min_length=1, max_length=128)
    expected_terms_version: int = Field(ge=1)
    expected_receipt_version: int = Field(ge=1)


class SavedSchedule(Schema):
    refund_id: str
    original_amount: Won | None
    agreed_total: Won
    terms_version: int
    installments: list[InstallmentInput]
    confirmed_at: AwareDatetime
    allocations: dict[str, str] = Field(default_factory=dict)


class AnswerChoice(StrEnum):
    RECEIVED = "received"  # 받았어요
    NOT_RECEIVED = "not_received"  # 아직이에요
    DUE_CHANGED = "due_changed"  # 기한 바뀜


class AnswerIn(Schema):
    answer: AnswerChoice
    expected_terms_version: int = Field(ge=1)
    receipt: ReceiptIn | None = None  # received일 때만. 없으면 증빙 대기 HOLD
    new_due_on: date | None = None  # due_changed일 때만. 없으면 HOLD

    @model_validator(mode="after")
    def _check(self) -> "AnswerIn":
        if self.receipt is not None and self.answer is not AnswerChoice.RECEIVED:
            raise ValueError("receipt는 received 답변에만")
        if self.new_due_on is not None and self.answer is not AnswerChoice.DUE_CHANGED:
            raise ValueError("new_due_on은 due_changed 답변에만")
        return self


class CheckIn(Schema):
    as_of: AwareDatetime
    replay_id: str | None = Field(default=None, min_length=1, max_length=64)


# ── 저장 기록 ────────────────────────────────────────────────
class PendingTerms(Schema):
    """확인 전인 업체 정정 (예정 중인 약속에만). confirm이 반영하면서 terms_version+1."""

    reply_id: str
    due_on: date | None
    due_basis: DueBasis
    amount: Won | None
    received_at: AwareDatetime


class FollowupDraft(Schema):
    """'아직이에요' 뒤 후속 문의 초안. 서버 템플릿, 발송하지 않는다 (승인 흐름은 P1)."""

    draft_id: str
    refund_id: str
    terms_version: int = Field(ge=1)
    body: str
    status: DraftStatus = DraftStatus.PENDING_APPROVAL
    created_at: AwareDatetime


class StoredReply(Schema):
    reply_id: str
    refund_id: str
    payload_hash: str
    reply_text: str
    candidate: RefundReplyCandidate
    received_at: AwareDatetime
    conversation_context: ConversationContext | None = None


class TermsRecord(Schema):
    """바뀌기 전 조건 한 벌. 조건이 바뀔 때마다(_apply_terms) 옛 것을 여기에 남긴다."""

    terms_version: int = Field(ge=1)
    due_on: date | None
    due_basis: DueBasis
    amount: Won | None
    reply_id: str | None  # 그 조건의 근거가 된 업체 답변 (사용자가 직접 바꿨으면 None)
    replaced_at: AwareDatetime


class ReplyView(Schema):
    """화면에 보여 줄 업체 답변 원문과 인용. 인용은 원문에 있는 글자 그대로다."""

    reply_id: str
    message_date: date
    reply_text: str
    due_quote: str | None
    amount_quote: str | None
    corrects_reply_id: str | None
    received_at: AwareDatetime
    conversation_context: ConversationContext | None = None


@dataclass
class OwnerLedger:
    """한 사용자의 S17 상태 전부. 저장소는 이것을 통째로 사본 떠서 고치고, 성공하면 바꿔 끼운다.

    그래서 이벤트 · seen_keys · sequence · 멱등 기록이 항상 함께 반영되거나 함께 버려진다.
    """

    owner_id: str
    promises: dict[str, RefundPromise] = field(default_factory=dict)
    pending_terms: dict[str, PendingTerms] = field(default_factory=dict)  # refund_id →
    replies: dict[str, StoredReply] = field(default_factory=dict)  # reply_id →
    followups: dict[str, FollowupDraft] = field(default_factory=dict)  # draft_id →
    preferences: dict[str, Preference] = field(default_factory=dict)  # refund_id →
    cases: list[RefundCase] = field(default_factory=list)
    events: list[EventEnvelope] = field(default_factory=list)
    seen_keys: set[str] = field(default_factory=set)  # D+1 tick 중복 방지 키
    asked_cycles: set[str] = field(default_factory=set)  # 수령 확인을 이미 물은 (약속·기한·버전)
    last_asked: dict[str, datetime] = field(
        default_factory=dict
    )  # refund_id → 마지막으로 물은 as_of
    terms_history: dict[str, list[TermsRecord]] = field(default_factory=dict)  # refund_id →
    receipt_corrections: list[dict] = field(default_factory=list)
    schedules: dict[str, SavedSchedule] = field(default_factory=dict)
    schedule_history: dict[str, list[SavedSchedule]] = field(default_factory=dict)
    schedule_adjustments: list[dict] = field(default_factory=list)
    unused_values: dict[str, int] = field(default_factory=dict)  # refund_id → 답변 접수 때 받은 값
    request_confirmed_at: dict[str, datetime] = field(default_factory=dict)  # refund_id →
    idempotency: dict[str, tuple[str, dict]] = field(default_factory=dict)  # 키 → (지문, 응답)
    last_sequence: int = 0

    def next_sequence(self) -> int:
        self.last_sequence += 1
        return self.last_sequence


# ── 출력 ────────────────────────────────────────────────────
class RefundView(Schema):
    """화면 한 장에 필요한 서버 사실. 판단(단계·완료)은 서버가 하고 화면은 문구로만 바꾼다."""

    refund: RefundPromise
    confirmed_received: Won
    remaining: Won | None  # 금액 모르면 None
    pending_terms: PendingTerms | None = None
    followups: list[FollowupDraft] = []
    # 가장 최근 판정. 같은 요청 재전송(SILENT duplicate_event)은 상태를 바꾸지 않으므로 건너뛴다
    latest_case: RefundCase | None = None
    replies: list[ReplyView] = []  # 받은 순서
    terms_history: list[TermsRecord] = []  # 바뀌기 전 조건들, 오래된 것부터. 비면 정정 없음
    receipt_corrections: list[dict] = []
    schedule: dict | None = None
    schedule_history: list[SavedSchedule] = []
    schedule_adjustments: list[dict] = []
    reminder_enabled: bool | None = None  # None = 안 고름(D+1에 물어봄), False = 끔
    last_asked_at: AwareDatetime | None = None  # D+1 수령 확인을 마지막으로 물은 기준 시각(as_of)
    unused_value: Won | None = None  # 출발 사건의 미사용 금액 (답변 접수 때 받은 값)
    request_confirmed_at: AwareDatetime | None = None  # "실제로 요청했어요"를 확인한 시각


class RefundDetail(RefundView):
    cases: list[RefundCase] = []


class Outcome(Schema):
    """변경 요청 하나의 판정 결과. 중복 재전송도 SILENT 판정 한 건으로 기록한다 (통제·추적).

    같은 Idempotency-Key 재전송은 판정을 새로 만들지 않고 처음 응답을 그대로 돌려준다.
    """

    decision: Decision
    reasons: list[RefundReasonCode]
    case: RefundCase
    refund: RefundView


class CheckOut(Schema):
    events: list[EventEnvelope]
    outcomes: list[Outcome]
