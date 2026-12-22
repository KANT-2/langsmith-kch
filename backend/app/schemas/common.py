"""공용 기본형과 값 목록. 값(문자열)은 프론트·JSON·LLM 구조화 출력에서 그대로 쓴다.

- 돈은 전부 int, 단위 원. 소수 없음
- 날짜는 date("2026-12-25"), 시각은 datetime(ISO 8601, 시간대 포함 권장)
- 값 목록을 바꾸면 frontend/lib/types.ts와 data/fixtures도 같이 바꾼다
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

Won = int
"""금액 (원). 1920000 = 192만 원."""


class Schema(BaseModel):
    """모든 스키마의 부모. 모르는 필드가 오면 에러를 낸다 (JSON 오타를 바로 잡기 위해)."""

    model_config = ConfigDict(extra="forbid")


class Decision(StrEnum):
    """최종 판정. 화면 문구: 준비했어요 / 조용히 확인했어요 / 확인이 더 필요해요."""

    ACTION = "ACTION"
    SILENT = "SILENT"
    HOLD = "HOLD"


class NoticeType(StrEnum):
    """공지 분류기(PM)의 출력 값."""

    CLOSURE = "closure"  # 운영 종료 · 폐업
    SUSPENSION = "suspension"  # 휴업 (기간 있음)
    TRANSFER = "transfer"  # 다른 업체가 회원권 승계
    RUMOR = "rumor"  # 공식 공지가 아닌 소문 · 전언
    OTHER = "other"  # 위 어디에도 해당하지 않음 (가격 안내 등)


class PaymentMethod(StrEnum):
    CARD_INSTALLMENT = "card_installment"  # 신용카드 할부
    CARD_LUMP_SUM = "card_lump_sum"  # 신용카드 일시불
    BANK_TRANSFER = "bank_transfer"  # 계좌이체 · 체크카드
    CASH = "cash"


class ReasonCode(StrEnum):
    """판정 이유. 화면 설명과 평가(판정 일치율)에 쓴다. 한 사건에 여러 개 가능."""

    # SILENT 쪽
    BACKLOG_AT_START = "backlog_at_start"  # 처음 켰을 때 쌓여 있던 과거 공지
    ALREADY_RESOLVED = "already_resolved"  # 환급 입금·카드사 접수 등 해결 기록 (S08)
    DUPLICATE_NOTICE = "duplicate_notice"  # 같은 공지 재수신 (S02)
    OTHER_BRANCH = "other_branch"  # 내 지점이 아님
    NO_REMAINING_SESSIONS = "no_remaining_sessions"  # 이용권 다 씀 (사용자 D)
    SHORT_SUSPENSION_NO_IMPACT = "short_suspension_no_impact"  # 횟수제 단기 휴업 (S09)
    NOT_RELEVANT = "not_relevant"  # 돈이 걸린 일이 아님
    # HOLD 쪽
    MISSING_NOTICE_SOURCE = "missing_notice_source"  # 공지 원문 없음, 소문만 (S04)
    MISSING_CONTRACT_INFO = "missing_contract_info"  # 회차·환불 조항 누락, 사진 흐림
    STATUS_CONFLICT = "status_conflict"  # 공지와 사업자 상태 조회가 어긋남
    CITATION_NOT_VERIFIED = "citation_not_verified"  # 인용 조항을 원문에서 못 찾음
    # 종료·승계 낱말이 부정문·정상 운영과 함께 있음 (리뷰 010)
    CLASSIFICATION_UNCERTAIN = "classification_uncertain"
    BRANCH_UNCLEAR = "branch_unclear"  # 업체명 없이 다른 지점 이름만 있어 내 지점인지 불확실
    # ACTION 쪽
    CLOSURE_WITH_REMAINING = "closure_with_remaining"  # 종료 + 남은 회차 + 미해결
    CORRECTION_RECEIVED = "correction_received"  # 승인 대기 중 정정 공지 (S03)
    STATUS_CLOSED_NO_NOTICE = "status_closed_no_notice"  # 공지 없이 조회상 폐업 (잠수 폐업)
    # 순서
    NEWER_NOTICE_EXISTS = "newer_notice_exists"  # 처리 중 더 최근 관련 공지가 먼저 반영됨 (SILENT)
    # 거절한 추천 7일 쿨다운 (S.memory)
    RECOMMEND_DECLINED = "recommend_declined"  # 같은 조건 추천을 거절해 7일 동안 다시 권하지 않음

    # Personal 판단(PR #20)이 내는 이유 — PM 합의 12/17. 공지·공통 사용분
    # SILENT
    ALL_ROUTES_RESOLVED = "all_routes_resolved"  # 모든 요청 경로가 이미 처리됨
    NO_IMPACT = "no_impact"  # 공지가 내 이용권에 영향 없음 (다 쓴 이용권 포함)
    NO_NEW_FACTS = "no_new_facts"  # 이미 처리한 사건에 새 사실 없음
    UNRELATED_EVENT = "unrelated_event"  # 내 약속과 무관한 소식
    SEMANTIC_DUPLICATE = "semantic_duplicate"  # 말만 다른 같은 공지 (공통 precheck)
    # HOLD
    AGREEMENT_UNCONFIRMED = "agreement_unconfirmed"  # 어떤 약속(이용권)인지 확인 필요
    EVENT_ORDER_UNCERTAIN = "event_order_uncertain"  # 소식 발생 순서가 불분명
    EXECUTION_FAILED = "execution_failed"  # 판단 실행 실패 (모델 오류·예산 초과) → 사람 확인
    IMPACT_UNKNOWN = "impact_unknown"  # 실제 영향 여부 확인 필요
    EVIDENCE_CONFLICT = "evidence_conflict"  # 정정·증빙이 서로 맞지 않거나 취소됨 (공통 precheck)
    # ACTION
    SUSPENSION_AFFECTS_AGREEMENT = "suspension_affects_agreement"  # 휴업이 이용에 영향 (근거 필요)
    SUCCESSION_NOTICE = "succession_notice"  # 양도·승계 공지 (근거 필요)
    # 공식 공지로 이용 기한이 줄어 남은 횟수에 영향 (근거 필요, 12/21 정책 2)
    EXPIRY_SHORTENED = "expiry_shortened"


class Route(StrEnum):
    """요청 경로 = 요청서 종류."""

    CARD_COMPANY = "card_company"  # 카드사: 남은 할부금 지급 거절 요청
    BUSINESS = "business"  # 센터: 계약 해지 · 환급 요청
    CONSUMER_AGENCY = "consumer_agency"  # 한국소비자원 피해구제 신청 자료
    SUCCESSOR = "successor"  # 승계 업체: 승계 이용 또는 거절 선택
    GUARANTOR = "guarantor"  # 보증기관: 선수금 보증 청구 (보증이 확인된 경우)


class Citation(Schema):
    """근거 인용. 검증(verify/citations.py)이 원문에 실제로 있는지 확인한다."""

    citation_id: str  # 이 인용의 ID. writer는 이 ID로 고른다 (입력에 없는 ID면 거부)
    source_id: str  # data/sources 문서 ID, 예: "installment_act"
    article: str  # 조항 위치, 예: "제16조 제2항"
    quote: str  # 원문에서 그대로 가져온 문장
    source_version: str | None = None  # 시행일·개정일 등, 예: "2026-07-20"
