from datetime import date

from app.refund.legal_retrieval import SOURCES, retrieve, retrieve_cases, review_plan
from app.refund.models import PaymentPlanIn


def test_installments_and_additional_amount_are_separate_and_sum_checked():
    result = review_plan(
        PaymentPlanIn(
            as_of=date(2026, 12, 18),
            question="90만 원 대신 100만 원을 3개월에 나눠 준대요",
            original_amount=900_000,
            offered_total=1_000_000,
            installments=[330_000, 330_000, 330_000],
        )
    )
    assert result["installment_sum"] == 990_000
    assert any("10,000원" in w for w in result["warnings"])
    assert result["original_amount"] == 900_000
    assert result["offered_total"] == 1_000_000
    assert result["offered_difference"] == 100_000
    assert result["decision"] == "HOLD"
    assert all(c["applicability"] == "needs_review" for c in result["citations"])


def test_mixed_payment_does_not_count_as_received():
    result = review_plan(
        PaymentPlanIn(
            as_of=date(2026, 12, 18),
            question="60만 원은 현금, 30만 원은 상품권으로 준대요",
            offered_total=900_000,
            cash_amount=600_000,
            noncash_value=300_000,
            acceptance="unknown",
            noncash_received="not_received",
        )
    )
    assert [c["id"] for c in result["citations"]] == ["civil_code:art466"]
    assert result["recorded_receipt"] is False
    assert result["decision"] == "HOLD"
    assert any("동의" in w for w in result["warnings"])


def test_unsupported_question_old_version_and_tampered_quote_abstain():
    assert retrieve("운동 자세를 알려줘", set(), date(2026, 12, 18)) == []
    assert retrieve("상품권", {"noncash"}, date(2025, 1, 1)) == []
    assert retrieve("상품권", {"noncash"}, date(2027, 1, 1)) == []
    source = next(s for s in SOURCES if s["id"] == "civil_code:art466")
    expired = dict(source, effective_until="2026-12-18")
    assert retrieve("상품권", {"noncash"}, date(2026, 12, 18), [expired]) == []
    broken = dict(source, quote="없는 인용문")
    assert retrieve("상품권", {"noncash"}, date(2026, 12, 18), [broken]) == []


def test_cases_are_retrieved_only_for_relevant_topics_and_dates():
    assert retrieve_cases({"noncash"}, date(2026, 12, 18)) == []
    assert retrieve_cases({"additional"}, date(2025, 1, 1)) == []
    cases = retrieve_cases({"additional"}, date(2026, 12, 18))
    assert [c["id"] for c in cases] == ["kca:pt-2025-07-03"]
    assert cases[0]["applicability"] == "analogy_only"
    assert "미확인" in cases[0]["license"]
