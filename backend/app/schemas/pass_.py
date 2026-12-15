"""이용권(Pass) 묶음: 사용자 · 업체 · 계약 · 결제 · 이용 · 해결 기록.

data/fixtures의 사용자 A·B·C·D JSON 하나가 Pass 하나다.
남은 회차·금액 같은 계산값은 여기 두지 않는다 (verify가 계산).

"모름"은 None(또는 unknown)으로 둔다. 0이나 False로 채우지 않는다.
계약서에서 못 읽은 값이 있으면 Pass.missing_fields()가 알려 주고, 판단은 HOLD
(ReasonCode.MISSING_CONTRACT_INFO)로 간다 (S04). 추측으로 채워 계산하지 않는다.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from .common import PaymentMethod, Route, Schema, Won


class Member(Schema):
    member_id: str
    display_name: str  # 화면 표시용, 예: "사용자 A" (실명 금지)


class Business(Schema):
    business_id: str
    name: str  # 예: "A필라테스"
    branch: str | None = None  # 예: "연남점"
    biz_reg_no: str | None = None  # 사업자번호. 데모는 가상 값


class GuaranteeStatus(StrEnum):
    """선수금 보증(보증보험 등). 확인 못 한 것과 없다고 확인한 것을 구분한다."""

    UNKNOWN = "unknown"  # 확인 못 함 (기본값). 보증기관 경로를 빼면 안 됨 → 확인 목록에 올림
    NOT_STATED = "not_stated"  # 계약서를 읽었고 보증 기재가 없음
    STATED = "stated"  # 계약서에 보증 기재 있음 (실제 가입은 미확인)
    VERIFIED = "verified"  # 보증기관 등에서 실제 가입 확인


class ContractClause(Schema):
    clause_id: str  # 예: "c7"
    title: str  # 예: "환불"
    text: str


class Contract(Schema):
    product_name: str  # 예: "40회 이용권"
    total_sessions: int | None = Field(default=..., gt=0)  # None = 계약서에서 못 읽음
    price: Won | None = Field(default=..., ge=0)  # None = 못 읽음
    signed_on: date
    expires_on: date | None = None  # 횟수제라도 유효기간이 있으면
    prepayment_guarantee: GuaranteeStatus = GuaranteeStatus.UNKNOWN
    clauses: list[ContractClause] = []
    version: int = 1  # 계약이 바뀌면 올림 (장부·승인 재확인용)


class Installment(Schema):
    months: int = Field(ge=2)  # 할부 개월 수
    paid_count: int = Field(ge=0)  # 지금까지 청구된 회차 수
    next_billing_on: date | None = None  # 다음 청구일. 완납이면 None

    @model_validator(mode="after")
    def _paid_within_months(self) -> Self:
        if self.paid_count > self.months:
            raise ValueError("paid_count가 months보다 클 수 없습니다")
        if self.paid_count == self.months and self.next_billing_on is not None:
            raise ValueError("완납이면 next_billing_on은 None이어야 합니다")
        return self


class Payment(Schema):
    method: PaymentMethod
    amount: Won = Field(ge=0)  # 총 결제 금액
    paid_on: date  # 결제(승인)일
    card_label: str | None = None  # 예: "가상카드". 실제 카드사 이름 금지
    installment: Installment | None = None

    @model_validator(mode="after")
    def _installment_only_for_card_installment(self) -> Self:
        is_inst = self.method == PaymentMethod.CARD_INSTALLMENT
        if is_inst and self.installment is None:
            raise ValueError("card_installment에는 installment가 필요합니다")
        if not is_inst and self.installment is not None:
            raise ValueError("card_installment가 아니면 installment를 넣지 않습니다")
        return self


class Usage(Schema):
    used_sessions: int | None = Field(default=..., ge=0)  # None = 이용 기록 없음·모름
    last_used_on: date | None = None


class ResolutionKind(StrEnum):
    # 해결됨 → 사전 차단에서 SILENT (S08)
    REFUND_RECEIVED = "refund_received"  # 환급 입금됨
    INSTALLMENT_STOPPED = "installment_stopped"  # 카드사가 남은 할부 청구를 멈춤
    SUCCESSOR_ACCEPTED = "successor_accepted"  # 승계 업체에서 계속 이용하기로 함
    # 진행 중 → 해결 아님. 같은 경로 요청서를 다시 만들지 않는 데만 쓴다
    CLAIM_FILED = "claim_filed"  # 카드사·센터·소비자원에 신청함


RESOLVED_KINDS = frozenset(
    {
        ResolutionKind.REFUND_RECEIVED,
        ResolutionKind.INSTALLMENT_STOPPED,
        ResolutionKind.SUCCESSOR_ACCEPTED,
    }
)


class Resolution(Schema):
    """해결·진행 기록. RESOLVED_KINDS에 속하는 것만 '해결됨'이다."""

    kind: ResolutionKind
    route: Route | None = None  # 어느 경로의 기록인지 (claim_filed면 필수)
    recorded_at: datetime
    note: str = ""

    @model_validator(mode="after")
    def _claim_needs_route(self) -> Self:
        if self.kind == ResolutionKind.CLAIM_FILED and self.route is None:
            raise ValueError("claim_filed에는 route가 필요합니다")
        return self


class Pass(Schema):
    pass_id: str
    member: Member
    business: Business
    contract: Contract
    payment: Payment
    usage: Usage
    resolutions: list[Resolution] = []

    @model_validator(mode="after")
    def _usage_within_total(self) -> Self:
        used, total = self.usage.used_sessions, self.contract.total_sessions
        if used is not None and total is not None and used > total:
            raise ValueError("used_sessions가 total_sessions보다 클 수 없습니다")
        return self

    def missing_fields(self) -> list[str]:
        """금액 계산에 필요한데 모르는 값. 비어 있지 않으면 HOLD (S04)."""
        missing = []
        if self.contract.total_sessions is None:
            missing.append("contract.total_sessions")
        if self.contract.price is None:
            missing.append("contract.price")
        if self.usage.used_sessions is None:
            missing.append("usage.used_sessions")
        return missing

    def is_resolved(self) -> bool:
        return any(r.kind in RESOLVED_KINDS for r in self.resolutions)
