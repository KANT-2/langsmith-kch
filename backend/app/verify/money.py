"""돈 두 가지 계산. AI가 아니라 코드가 확정한다. 두 금액은 서로 다른 돈이라 더하지 않는다.

- 받지 못한 수업 금액 = 가격 ÷ 총 회차 × 남은 회차 (단순 환산. 실제 환급식은 원문 확인 후)
- 남은 할부 원금 = 가격 ÷ 할부 개월 × 남은 개월 (할부 수수료 제외)
모르는 값이 있으면 계산하지 않고 None (호출 쪽에서 HOLD).
"""

from app.schemas import MoneySummary, Pass, PaymentMethod


def _man(won: int) -> str:
    return f"{won // 10000:,}만 원" if won % 10000 == 0 else f"{won:,}원"


def summarize(p: Pass) -> MoneySummary:
    price, total, used = p.contract.price, p.contract.total_sessions, p.usage.used_sessions
    if price is None or total is None or used is None:
        return MoneySummary(basis="계약 금액이나 회차를 확인하지 못해 계산하지 않았어요")

    remaining = total - used
    unused = price * remaining // total
    basis = f"{_man(price)} ÷ {total}회 × 남은 {remaining}회 (단순 환산)"

    principal = next_billing = None
    inst = p.payment.installment
    if p.payment.method == PaymentMethod.CARD_INSTALLMENT and inst is not None:
        left = inst.months - inst.paid_count
        principal = p.payment.amount * left // inst.months
        next_billing = inst.next_billing_on
        basis += f" / 할부 {_man(p.payment.amount)} ÷ {inst.months}개월 × 남은 {left}개월"

    return MoneySummary(
        unused_value=unused,
        remaining_installment_principal=principal,
        next_billing_on=next_billing,
        remaining_sessions=remaining,
        basis=basis,
    )
