"""이용권(Pass) 묶음: 사용자 · 업체 · 계약 · 결제 · 이용 · 해결 기록.

data/fixtures의 사용자 A·B·C·D JSON 하나가 Pass 하나다.
남은 회차·금액 같은 계산값은 여기 두지 않는다 (verify가 계산).
"""

from datetime import date, datetime
from typing import Self

from pydantic import Field, model_validator

from .common import PaymentMethod, Schema, Won


class Member(Schema):
    member_id: str
    display_name: str  # 화면 표시용, 예: "사용자 A" (실명 금지)


class Business(Schema):
    business_id: str
    name: str  # 예: "A필라테스"
    branch: str | None = None  # 예: "연남점"
    biz_reg_no: str | None = None  # 사업자번호. 데모는 가상 값


class ContractClause(Schema):
    clause_id: str  # 예: "c7"
    title: str  # 예: "환불"
    text: str


class Contract(Schema):
    product_name: str  # 예: "40회 이용권"
    total_sessions: int = Field(gt=0)
    price: Won = Field(ge=0)
    signed_on: date
    expires_on: date | None = None  # 횟수제라도 유효기간이 있으면
    has_prepayment_guarantee: bool = False  # 선수금 보증보험 등 기재 여부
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
    used_sessions: int = Field(ge=0)
    last_used_on: date | None = None


class Resolution(Schema):
    """해결 기록. 하나라도 있으면 사전 차단에서 SILENT (S08)."""

    kind: str  # 예: "refund_received", "card_claim_filed"
    recorded_at: datetime
    note: str = ""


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
        if self.usage.used_sessions > self.contract.total_sessions:
            raise ValueError("used_sessions가 total_sessions보다 클 수 없습니다")
        return self
