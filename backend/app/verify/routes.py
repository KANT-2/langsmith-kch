"""요청 경로 정하기 (코드 규칙). 어떤 요청서를 만들고, 무엇을 왜 뺐는지.

보증기관 경로 규칙 (12/15 결정):
- verified    → 경로 포함
- stated      → 경로 포함 + 확인 항목 "실제 가입 확인"
- not_stated  → 경로 제외(계약서에 기재 없음) + 확인 항목 "센터에 가입 여부 묻기". 판정은 그대로
- unknown     → 제외하지 않음, 경로도 만들지 않음 + 확인 항목 "계약서에서 보증 기재 확인"
이미 해결됐거나 신청한 경로는 빼고 이유를 남긴다.
"""

from dataclasses import dataclass, field

from app.schemas import ExcludedRoute, GuaranteeStatus, Pass, PaymentMethod, Route

CHECK_GUARANTEE_VERIFY = "보증기관에 선수금 보증 가입이 실제로 됐는지 확인해 주세요"
CHECK_GUARANTEE_ASK = "센터에 선수금 보증(보증보험) 가입 여부를 물어보세요"
CHECK_GUARANTEE_READ = "계약서에 선수금 보증(보증보험) 내용이 있는지 확인해 주세요"


@dataclass
class RoutePlan:
    routes: list[Route] = field(default_factory=list)
    excluded: list[ExcludedRoute] = field(default_factory=list)
    checklist: list[str] = field(default_factory=list)

    def exclude(self, route: Route, reason: str) -> None:
        self.excluded.append(ExcludedRoute(route=route, reason=reason))


def plan_routes(p: Pass) -> RoutePlan:
    plan = RoutePlan()

    # 카드사: 남은 할부금이 있을 때만
    pay, inst = p.payment, p.payment.installment
    if pay.method == PaymentMethod.CARD_INSTALLMENT and inst and inst.paid_count < inst.months:
        plan.routes.append(Route.CARD_COMPANY)
    elif pay.method == PaymentMethod.CARD_INSTALLMENT:
        plan.exclude(Route.CARD_COMPANY, "할부를 모두 내서 멈출 할부금이 없어요")
    elif pay.method == PaymentMethod.CARD_LUMP_SUM:
        plan.exclude(Route.CARD_COMPANY, "일시불 결제라 남은 할부금이 없어요")
    else:
        plan.exclude(Route.CARD_COMPANY, "카드 할부로 결제하지 않았어요")

    # 센터: 해지·환급 요청은 항상
    plan.routes.append(Route.BUSINESS)

    # 보증기관
    g = p.contract.prepayment_guarantee
    if g == GuaranteeStatus.VERIFIED:
        plan.routes.append(Route.GUARANTOR)
    elif g == GuaranteeStatus.STATED:
        plan.routes.append(Route.GUARANTOR)
        plan.checklist.append(CHECK_GUARANTEE_VERIFY)
    elif g == GuaranteeStatus.NOT_STATED:
        plan.exclude(Route.GUARANTOR, "계약서에 선수금 보증 기재가 없어요")
        plan.checklist.append(CHECK_GUARANTEE_ASK)
    else:
        plan.checklist.append(CHECK_GUARANTEE_READ)

    # 이미 해결·신청한 경로 빼기
    for route, reason in [
        *((r, "이미 해결됐어요") for r in p.resolved_routes()),
        *((r, "이미 신청했어요") for r in p.filed_routes()),
    ]:
        if route in plan.routes:
            plan.routes.remove(route)
            plan.exclude(route, reason)
    return plan
