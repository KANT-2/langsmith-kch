"""리뷰 011 #41·#42: 근거 라벨·값 형식, 요가 용품 업종 오분류."""

import pytest

from app.approval.info import InfoKind, check_value, classify_info
from app.graph.evidence import required_clauses
from app.schemas import Route
from tests.test_flow import user


@pytest.mark.parametrize("label", ["자료 출처", "규정 번호", "참고 문서", "관련 법률 조문"])
def test_evidence_like_labels_are_evidence(label):
    assert classify_info(label) == InfoKind.EVIDENCE


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("센터 홈페이지", "abc.com"),
        ("담당자 이름", "see abc.co.kr"),
        ("결제일", "abc"),
        ("계약 날짜", "어제쯤"),
        ("결제 금액", "많이"),
    ],
)
def test_bad_values_rejected(label, value):
    assert check_value(label, value) is not None


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("결제일", "2026-11-03"),
        ("결제일", "매월 25일"),
        ("계약 날짜", "2026년 3월 2일"),
        ("결제 금액", "300,000원"),
        ("이메일", "kim.yeon@example.com"),
        ("성명", "김연남"),
    ],
)
def test_good_values_pass(label, value):
    assert check_value(label, value) is None


def test_yoga_mat_shop_is_not_yoga_terms():
    p = user(
        "pass-m", business__name="B요가매트 쇼핑몰", contract__product_name="요가매트 정기배송"
    )
    ids = [s.article_id for s in required_clauses(Route.BUSINESS, p)]
    assert not any(i.startswith("yoga_pilates_terms") for i in ids)


def test_yoga_studio_still_uses_yoga_terms():
    p = user("pass-y", business__name="C요가", contract__product_name="요가 10회권")
    ids = [s.article_id for s in required_clauses(Route.BUSINESS, p)]
    assert ids and ids[0].startswith("yoga_pilates_terms")
