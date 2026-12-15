"""사건(Case) · 요청서(Draft) · 처리 기록(Record) · 모의 발송함 · 진행 단계(SSE)."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import Field

from .common import Citation, Decision, ReasonCode, Route, Schema, Won
from .notice import NoticeClassification


class MoneySummary(Schema):
    """돈 두 가지. 서로 다른 돈이라 합치지 않는다. 계산 못 하면 None (HOLD)."""

    unused_value: Won | None = None  # 아직 받지 못한 수업 금액 (예: 192만 원)
    remaining_installment_principal: Won | None = None  # 앞으로 낼 할부 원금 (예: 160만 원)
    next_billing_on: date | None = None
    remaining_sessions: int | None = None
    basis: str = ""  # 계산 근거 한 줄, 예: "240만 원 ÷ 40회 × 32회 (단순 환산)"


class VersionSnapshot(Schema):
    """요청서를 만들 때 본 버전. 승인 직후 다시 비교해 다르면 승인 무효 (S03)."""

    notice_hash: str
    contract_version: int


class DraftStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"  # 승인됨, 모의 발송 직전
    MOCK_SENT = "mock_sent"  # 모의 발송함에 저장됨 (실제 발송 아님)
    REJECTED = "rejected"  # 사용자가 거절 (S07)
    INVALIDATED = "invalidated"  # 정정 공지·버전 변경으로 무효 (S03)


class EvidenceItem(Schema):
    label: str  # 예: "운영 종료 공지 캡처"
    source_ref: str | None = None  # 예: notice_id, "contract.c7", "payment"


class Draft(Schema):
    draft_id: str
    case_id: str
    route: Route
    title: str
    body: str
    citations: list[Citation] = []
    evidence: list[EvidenceItem] = []
    status: DraftStatus = DraftStatus.PENDING_APPROVAL
    snapshot: VersionSnapshot
    created_at: datetime


class Case(Schema):
    """공지 하나 × 이용권 하나에 대한 판단 결과."""

    case_id: str
    pass_id: str
    notice_id: str
    decision: Decision
    reasons: list[ReasonCode] = Field(min_length=1)
    summary: str  # 화면 한 줄 요약 (금지어 없이)
    classification: NoticeClassification | None = None  # 사전 차단에서 멈추면 None
    money: MoneySummary | None = None
    routes: list[Route] = []  # ACTION일 때 준비한 경로
    excluded_routes: dict[Route, str] = {}  # 뺀 경로와 이유 (예: 완납이라 카드사 제외)
    hold_checklist: list[str] = []  # HOLD일 때 사용자가 확인할 것
    draft_ids: list[str] = []
    supersedes_case_id: str | None = None  # 정정으로 다시 판단한 경우 이전 사건
    created_at: datetime


class RecordKind(StrEnum):
    NOTICE_RECEIVED = "notice_received"
    DECIDED = "decided"
    DRAFT_READY = "draft_ready"
    APPROVED = "approved"
    REJECTED = "rejected"
    INVALIDATED = "invalidated"
    MOCK_SENT = "mock_sent"


class Record(Schema):
    """처리 기록 한 줄. 침묵한 판단도 이유와 함께 남긴다."""

    record_id: str
    case_id: str | None = None
    kind: RecordKind
    at: datetime
    message: str


class OutboxItem(Schema):
    """모의 발송함 1건. draft_id당 정확히 1건만 생긴다 (S06)."""

    outbox_id: str
    draft_id: str
    route: Route
    saved_at: datetime


class ProgressStep(StrEnum):
    """SSE 진행 단계 이벤트 이름. 화면 문구 키와 1:1."""

    EVENT_RECEIVED = "event.received"
    PRECHECK_DONE = "precheck.done"
    CONTRACT_READ = "contract.read"
    RULES_SEARCH = "rules.search"
    VERIFY_DONE = "verify.done"
    DRAFT_READY = "draft.ready"


class ProgressEvent(Schema):
    step: ProgressStep
    case_id: str | None = None
    at: datetime
    detail: str = ""
