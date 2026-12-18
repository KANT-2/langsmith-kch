"""환불 후속 추적 (S17, 기획안 v1.5 05-6 B4 · 08-5 · 11-G). 시제품 — 팀 합의 전.

업체 답변 속 "언제까지 얼마를 돌려주겠다"를 세 번째 약속(AgreementKind.REFUND)으로 둔다.
- 이용권(Pass)과 이용권 이벤트(NOTICE만)는 바꾸지 않는다. 출발점 사건만 origin_case_id로 잇는다
- 구조는 차용(LoanAgreement · Repayment)과 같다: 금액 · 기한 · 조건 버전 · 증빙 확인된 수령만 합산
- 다른 점: 이자 없음, 업체는 앱 안 당사자가 아니라 양측 확인 대신 본인 + 증빙으로 완료
- 날짜·금액 후보는 모델이 뽑고, 상대 날짜 해석과 합산은 서버 코드가 한다 (LLM 숫자 사용 금지)
"""

from datetime import date
from enum import StrEnum

from pydantic import AwareDatetime, Field, model_validator

from .common import Decision, Schema, Won


class RefundStatus(StrEnum):
    PENDING_REVIEW = "pending_review"  # 답변에서 찾은 후보. 사용자 확인 전 (N6)
    ACTIVE = "active"  # 사용자가 확인한 예정 (A12)
    COMPLETED = "completed"  # 증빙 확인된 수령 합 ≥ 약속 금액 (서버 전이 함수만)
    CANCELLED = "cancelled"  # 사용자가 추적 중단 · 업체 거절 확인


class DueBasis(StrEnum):
    EXPLICIT_DATE = "explicit_date"  # "12월 25일까지"
    RELATIVE_RESOLVED = "relative_resolved"  # "다음 주 금요일" → 메시지 날짜 기준 서버 계산
    UNRESOLVED = "unresolved"  # "곧", "처리되는 대로", "영업일 기준" → 기한 없음 (HOLD)


class ReceiptStatus(StrEnum):
    PENDING = "pending"  # 입력만 됨, 증빙 확인 전 → 합산 안 함
    CONFIRMED = "confirmed"
    REVERSED = "reversed"  # 정정·취소 → 완료였다면 재판단


class ReceiptEvidence(Schema):
    evidence_id: str = Field(min_length=1, max_length=128)
    evidence_ref: str = Field(min_length=1, max_length=512)
    evidence_hash: str = Field(min_length=1, max_length=256)
    withdrawn: bool = False


class RefundReceipt(Schema):
    receipt_id: str
    amount: Won = Field(gt=0)
    on: date
    evidence_ref: str | None = None
    evidence_hash: str | None = None  # 같은 이체 내역 두 번 등록 차단 (S17-F)
    status: ReceiptStatus = ReceiptStatus.PENDING
    evidence_items: list[ReceiptEvidence] = []

    @model_validator(mode="after")
    def _check(self) -> "RefundReceipt":
        if self.status is ReceiptStatus.CONFIRMED and not (
            self.evidence_ref and self.evidence_hash
        ):
            raise ValueError("증빙 없이 확인된 수령은 없음")
        ids = [e.evidence_id for e in self.evidence_items]
        if len(ids) != len(set(ids)):
            raise ValueError("같은 증빙 ID가 두 번 있음")
        if self.evidence_items and self.status is ReceiptStatus.CONFIRMED:
            if not any(
                not e.withdrawn
                and e.evidence_ref == self.evidence_ref
                and e.evidence_hash == self.evidence_hash
                for e in self.evidence_items
            ):
                raise ValueError("확인된 수령에는 유효한 대표 증빙이 필요해요")
        return self


class RefundPromise(Schema):
    refund_id: str
    owner_id: str
    origin_case_id: str  # 출발 사건 (S01 Case). 모의 발송만으로는 만들지 않는다
    pass_id: str
    counterparty_ref: str  # 업체 식별자 (가상). 연락처 저장 안 함
    request_confirmed: bool = False  # 사용자가 "실제로 요청했어요"를 확인했는지
    amount: Won | None = Field(default=None, gt=0)  # None = 답변에 금액 없음 → 완료 판정 불가
    due_on: date | None = None
    due_basis: DueBasis = DueBasis.UNRESOLVED
    terms_version: int = Field(ge=1)  # 업체 정정(기한·금액)을 사용자가 확인하면 +1
    receipt_version: int = Field(default=0, ge=0)
    status: RefundStatus = RefundStatus.PENDING_REVIEW
    receipts: list[RefundReceipt] = []
    source_refs: list[str] = []  # 근거가 된 답변 reply_id · 인용 위치

    @model_validator(mode="after")
    def _check(self) -> "RefundPromise":
        if self.status is not RefundStatus.PENDING_REVIEW and self.due_on is None:
            raise ValueError("기한이 없으면 검토 대기(pending_review)여야 함")
        if (self.due_basis is DueBasis.UNRESOLVED) != (self.due_on is None):
            raise ValueError("기한 해석 근거와 due_on이 어긋남")
        if self.status is not RefundStatus.PENDING_REVIEW and not self.request_confirmed:
            raise ValueError("실제 요청 확인 전에는 예정(active)으로 올리지 않음")
        ids = [r.receipt_id for r in self.receipts]
        if len(ids) != len(set(ids)):
            raise ValueError("같은 수령 ID가 두 번 있음")
        hashes = [
            h
            for r in self.receipts
            if r.status is not ReceiptStatus.REVERSED
            for h in (
                [e.evidence_hash for e in r.evidence_items if not e.withdrawn]
                if r.evidence_items
                else ([r.evidence_hash] if r.evidence_hash else [])
            )
        ]
        if len(hashes) != len(set(hashes)):
            raise ValueError("같은 증빙이 두 번 반영됨")
        if self.receipts and self.receipt_version == 0:
            raise ValueError("수령 기록이 있으면 receipt_version ≥ 1")
        if self.status is RefundStatus.COMPLETED:
            if self.amount is None:
                raise ValueError("약속 금액을 모르면 완료(completed) 불가")
            if any(r.status is ReceiptStatus.PENDING for r in self.receipts):
                raise ValueError("증빙 확인 전 수령이 있으면 완료 불가")
            if self.confirmed_received() < self.amount:
                raise ValueError("확인된 수령 합이 약속 금액보다 적으면 완료 불가 (부분 수령)")
        return self

    def confirmed_received(self) -> int:
        return sum(r.amount for r in self.receipts if r.status is ReceiptStatus.CONFIRMED)

    def remaining(self) -> int | None:
        return None if self.amount is None else max(self.amount - self.confirmed_received(), 0)


class RefundReplyCandidate(Schema):
    """업체 답변에서 모델이 뽑은 후보. 원문 인용이 없으면 버린다. 확정은 사용자 (N6)."""

    reply_id: str
    message_date: date  # 답변이 쓰인 날 (받은 날 아님). 상대 날짜 해석 기준
    due_quote: str | None = None  # 원문 그대로 "다음 주 금요일까지"
    amount_quote: str | None = None
    amount: Won | None = Field(default=None, gt=0)
    corrects_reply_id: str | None = None  # 이전 답변을 바꾸는 정정이면 그 ID (S17-E)


class RefundReasonCode(StrEnum):
    # SILENT
    DUPLICATE_EVENT = "duplicate_event"  # 같은 답변 · 같은 증빙 (S17-F)
    ALREADY_COMPLETED = "already_completed"  # 완료 뒤 같은 tick (S17-B)
    REMINDER_OFF = "reminder_off"  # 수령 확인 알림 끔 (paired)
    STALE_TERMS = "stale_terms"  # 정정 전 기한의 tick (S17-E)
    ALREADY_ASKED_THIS_CYCLE = "already_asked_this_cycle"  # 이번 기한 이미 물어봄 · 미응답 (S17-F)
    # HOLD
    REQUEST_UNCONFIRMED = "request_unconfirmed"  # 실제 요청 여부 미확인
    DUE_UNRESOLVED = "due_unresolved"  # 모호한 날짜 (S17-C)
    AMOUNT_UNKNOWN = "amount_unknown"  # 금액 모름 → 완료 판정 보류
    AMOUNT_CONFLICT = "amount_conflict"  # 후보 금액 > 미사용 금액 등 충돌
    RECEIPT_UNVERIFIED = "receipt_unverified"  # 받았다고만 함, 증빙 없음
    # ACTION
    PROMISE_CANDIDATE = "promise_candidate"  # 답변에서 새 약속 발견 (N6)
    RECEIPT_CHECK_DUE = "receipt_check_due"  # 예정일 지남 → 받으셨나요? (H9, S17-A)
    NOT_RECEIVED_FOLLOWUP = "not_received_followup"  # "아직이에요" → 후속 문의 초안 (H4)
    PARTIAL_RECEIPT = "partial_receipt"  # 일부 수령, 잔액 유지 (S17-D)
    FULLY_RECEIVED = "fully_received"  # 완료 도장 (A13 → R4)
    CORRECTION_RECEIVED = "correction_received"  # 기한·금액 정정 → 옛 tick·초안 무효 (S17-E)


class RefundCase(Schema):
    case_id: str
    event_id: str
    refund_id: str
    decision: Decision
    reasons: list[RefundReasonCode] = Field(min_length=1)
    summary: str
    checklist: list[str] = []
    artifact_ids: list[str] = []
    supersedes_case_id: str | None = None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _check(self) -> "RefundCase":
        if self.decision is Decision.HOLD and not self.checklist:
            raise ValueError("HOLD는 확인 항목(checklist)이 있어야 함")
        if self.decision is not Decision.ACTION and self.artifact_ids:
            raise ValueError("ACTION이 아니면 결과물을 만들지 않음")
        return self
