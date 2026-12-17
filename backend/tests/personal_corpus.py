"""Synthetic, annotated evidence for grounding tests. NOT real legal sources."""

from datetime import date

from app.agents.personal_grounding import Annotated

PASS = frozenset({"prepaid_pass"})
CLOSURE = [
    Annotated(
        "s-terms-10",
        "제10조 사업자가 영업을 종료하는 경우 남은 이용료를 환급한다.",
        "syn-terms",
        "v2",
        date(2026, 1, 1),
        claims=frozenset({"closure_fact", "refund_basis"}),
        applies_to=PASS,
    ),
    Annotated(
        "s-guide-3",
        "폐업 시 미사용 회차에 해당하는 금액을 반환한다.",
        "syn-guide",
        "2025",
        date(2025, 1, 1),
        claims=frozenset({"closure_fact", "refund_basis"}),
        applies_to=PASS,
    ),
    Annotated(
        "s-law-16",
        "할부 거래에서 공급이 중단되면 남은 할부금 지급을 거절하는 항변을 할 수 있다.",
        "syn-law",
        "2024",
        date(2024, 6, 1),
        claims=frozenset({"installment_defense"}),
        applies_to=frozenset({"prepaid_pass", "installment"}),
    ),
]
CLOSURE_CITES = [
    ("s-terms-10", "영업을 종료하는 경우", "closure_fact"),
    ("s-guide-3", "미사용 회차에 해당하는 금액을 반환한다", "refund_basis"),
]
AS_OF = "2026-12-21"
