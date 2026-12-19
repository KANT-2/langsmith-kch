"""팀 공용 데이터 모양 (Pydantic). 담당: 테크 리드. 바꿀 때는 PR에 모든 역할 담당자를 리뷰어로.

- common.py  값 목록(Decision, NoticeType, PaymentMethod, ReasonCode, Route)과 Citation
- pass_.py   이용권 묶음 Pass = 사용자 · 업체 · 계약 · 결제 · 이용 · 해결 기록 (data/fixtures 1파일)
- notice.py  Notice(공지), NoticeClassification(공지 분류기 출력)
- case.py    Case(사건), MoneySummary, Draft(요청서), Record(처리 기록), OutboxItem, ProgressEvent
- writer.py  RequestWriterInput / RequestWriterOutput (요청서 작성 AI)
- personal.py AgreementRef(약속 참조), PersonalProfile·Preference(약속별 목표·알림·말투)
- event.py   EventEnvelope (공지·차용 대화·상대 응답·기한·상환을 담는 공통 이벤트 봉투)
- loan.py    차용 LoanAgreement·Repayment, LoanCase, LoanArtifact, 양측 확인, 모의 발송함·응답
- export.py  모델별 JSON Schema → docs/schemas/<모델>.schema.json (프론트 타입·fixtures 검사)

필드 이름은 영어 snake_case, 돈은 int(원), 날짜는 "YYYY-MM-DD".
"""

from .case import (
    Case,
    Draft,
    DraftOrigin,
    DraftStatus,
    EvidenceItem,
    ExcludedRoute,
    MoneySummary,
    OutboxItem,
    ProgressEvent,
    ProgressStep,
    ProvidedInfo,
    Record,
    RecordKind,
    VersionSnapshot,
)
from .common import (
    Citation,
    Decision,
    NoticeType,
    PaymentMethod,
    ReasonCode,
    Route,
    Won,
)
from .event import EventEnvelope, EventKind, SourceKind
from .loan import (
    ActorRole,
    ArtifactKind,
    ConfirmationState,
    ConfirmChoice,
    ConfirmTargetKind,
    CounterpartyResponse,
    FundedStatus,
    InterestKind,
    InterestTerms,
    LoanAgreement,
    LoanArtifact,
    LoanCase,
    LoanConfirmation,
    LoanOutboxItem,
    LoanReasonCode,
    LoanRole,
    LoanSnapshot,
    LoanStatus,
    Repayment,
    RepaymentStatus,
    ResponseChoice,
)
from .notice import Notice, NoticeChannel, NoticeClassification
from .pass_ import (
    Business,
    Contract,
    ContractClause,
    GuaranteeStatus,
    Installment,
    Member,
    Pass,
    Payment,
    Resolution,
    ResolutionKind,
    Usage,
)
from .personal import AgreementKind, AgreementRef, Goal, PersonalProfile, Preference, Tone
from .writer import RequestWriterInput, RequestWriterOutput, WriterDraft

EXPORTED_MODELS = [
    Pass,
    Notice,
    NoticeClassification,
    Case,
    Draft,
    Record,
    OutboxItem,
    ProgressEvent,
    RequestWriterInput,
    RequestWriterOutput,
    # 기획안 v1.3 신규 (기존 모델은 그대로)
    PersonalProfile,
    EventEnvelope,
    LoanAgreement,
    LoanCase,
    LoanArtifact,
    LoanConfirmation,
    LoanOutboxItem,
    CounterpartyResponse,
]

__all__ = [
    "ActorRole",
    "AgreementKind",
    "AgreementRef",
    "ArtifactKind",
    "ConfirmChoice",
    "ConfirmTargetKind",
    "ConfirmationState",
    "CounterpartyResponse",
    "EventEnvelope",
    "EventKind",
    "FundedStatus",
    "Goal",
    "InterestKind",
    "InterestTerms",
    "LoanAgreement",
    "LoanArtifact",
    "LoanCase",
    "LoanConfirmation",
    "LoanOutboxItem",
    "LoanReasonCode",
    "LoanRole",
    "LoanSnapshot",
    "LoanStatus",
    "PersonalProfile",
    "Preference",
    "Repayment",
    "RepaymentStatus",
    "ResponseChoice",
    "SourceKind",
    "Tone",
    "Business",
    "Case",
    "Citation",
    "Contract",
    "ContractClause",
    "Decision",
    "Draft",
    "DraftOrigin",
    "DraftStatus",
    "EXPORTED_MODELS",
    "EvidenceItem",
    "ExcludedRoute",
    "GuaranteeStatus",
    "Installment",
    "Member",
    "MoneySummary",
    "Notice",
    "NoticeChannel",
    "NoticeClassification",
    "NoticeType",
    "OutboxItem",
    "Pass",
    "Payment",
    "PaymentMethod",
    "ProgressEvent",
    "ProgressStep",
    "ProvidedInfo",
    "ReasonCode",
    "Record",
    "RequestWriterInput",
    "RequestWriterOutput",
    "RecordKind",
    "Resolution",
    "ResolutionKind",
    "Route",
    "Usage",
    "VersionSnapshot",
    "Won",
    "WriterDraft",
]
