"""resolve_due 확장 (환불 답변 fixture가 요구한 표현). 애매하면 UNRESOLVED가 원칙."""

from datetime import date

import pytest

from app.events.refund import resolve_due
from app.schemas.refund import DueBasis

E, R, U = DueBasis.EXPLICIT_DATE, DueBasis.RELATIVE_RESOLVED, DueBasis.UNRESOLVED
FRI = date(2026, 12, 18)
WED = date(2026, 12, 23)


@pytest.mark.parametrize(
    "quote,msg,expected,basis",
    [
        # 명시 날짜 표기
        ("2026.12.28까지", FRI, date(2026, 12, 28), E),
        ("2026-12-28", FRI, date(2026, 12, 28), E),
        ("2027년 1월 6일까지", date(2026, 12, 28), date(2027, 1, 6), E),
        ("12/30(수)까지", FRI, date(2026, 12, 30), E),
        ("12/30까지", FRI, date(2026, 12, 30), E),
        ("12월 24일(목)", FRI, date(2026, 12, 24), E),
        # 상대 표현
        ("금주 토요일까지", FRI, date(2026, 12, 19), R),
        ("차주 월요일", FRI, date(2026, 12, 21), R),
        ("이번주 금요일", FRI, date(2026, 12, 18), R),
        ("오늘 중으로", WED, WED, R),
        ("내일모레", WED, date(2026, 12, 25), R),
        ("다음 주 금요일(12월 25일)까지", FRI, date(2026, 12, 25), E),  # 둘이 같은 날이면 명시로
        # 애매 → UNRESOLVED
        ("다다음 주 월요일", FRI, None, U),  # '다음 주'로 잘못 읽지 않음
        ("다음 주 금요일(12월 26일)까지", FRI, None, U),  # 서로 다른 날짜
        ("12/30(목)까지", FRI, None, U),  # 괄호 요일 불일치 (12/30은 수요일)
        ("12월 24일경", FRI, None, U),
        ("24일 무렵", FRI, None, U),
        ("다음 주 금요일이나 월요일", FRI, None, U),
        ("12월 24일 또는 25일", FRI, None, U),
        ("오늘내일", WED, None, U),
        ("25일까지", FRI, None, U),  # 월 없음
        ("이달 말까지", FRI, None, U),
        ("영업일 기준 3~5일", FRI, None, U),
        ("2월 30일까지", FRI, None, U),  # 없는 날짜 → 예외 대신 HOLD
        ("13/45", FRI, None, U),
        ("이번 주 월요일까지", FRI, None, U),  # 답변 날짜보다 이른 날
        ("12월 1일까지", FRI, None, U),
        ("", FRI, None, U),
        (None, FRI, None, U),
    ],
)
def test_resolve_due_extended(quote, msg, expected, basis):
    assert resolve_due(quote, msg) == (expected, basis)


def test_correction_word_is_not_hedge():
    # '변경'의 '경'을 추정 표현(24일경)으로 보면 안 됨
    assert resolve_due("1월 8일로 변경되었습니다", FRI) == (date(2027, 1, 8), E)
