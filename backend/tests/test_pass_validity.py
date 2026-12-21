"""사용 기한 규정·계약 조항 원문 읽기 (사진·문서 인식 뒤 단계)."""

from datetime import date

import pytest

from app.main import app
from app.passes.ocr import extract_fields
from app.passes.validity import add_period, apply_to_draft, read_clauses, read_validity

PAID = date(2026, 3, 15)


@pytest.mark.parametrize(
    ("text", "expires", "computed"),
    [
        ("결제일로부터 1년 이내 사용 가능합니다.", date(2027, 3, 15), True),
        ("구매 후 6개월 안에 사용해 주세요.", date(2026, 9, 15), True),
        ("등록일부터 90일 동안 이용할 수 있습니다.", date(2026, 6, 13), True),
        ("시술권은 올해 안에 소진해야 합니다.", date(2026, 12, 31), True),
        ("당해 연도 내 사용분에 한합니다.", date(2026, 12, 31), True),
        ("2027.03.31까지 사용 가능", date(2027, 3, 31), False),
        ("유효기간 2026.01.01 ~ 2026.12.31", date(2026, 12, 31), False),
        ("12월 31일까지 사용하셔야 합니다.", date(2026, 12, 31), True),
    ],
)
def test_validity_rules(text, expires, computed):
    v = read_validity(text, signed_on=PAID, paid_on=PAID)
    assert v is not None
    assert v.expires_on == expires
    assert v.computed is computed
    assert v.rule  # 원문 문장을 남긴다


def test_unknown_start_leaves_date_empty():
    v = read_validity("첫 시술일부터 6개월 이내 사용", signed_on=PAID, paid_on=PAID)
    assert v is not None and v.expires_on is None and "시작일을 몰라" in v.basis


def test_missing_base_date_leaves_date_empty():
    v = read_validity("결제일로부터 1년 이내 사용", signed_on=None, paid_on=None)
    assert v is not None and v.expires_on is None


def test_no_rule_returns_none():
    assert (
        read_validity("업체명: E필라테스\n상품명: 20회 이용권", signed_on=PAID, paid_on=PAID)
        is None
    )


def test_add_period_month_end():
    assert add_period(date(2026, 1, 31), 1, "개월") == date(2026, 2, 28)
    assert add_period(date(2024, 2, 29), 1, "년") == date(2025, 2, 28)


def test_clauses_keep_original_sentences_and_skip_label_lines():
    text = (
        "업체명: 맑은피부과\n결제금액: 1,200,000원\n결제일: 2026-03-15\n"
        "결제일로부터 1년 이내 사용 가능하며 기한이 지나면 잔여 횟수는 소멸됩니다.\n"
        "1회에 한해 3개월 연장할 수 있습니다.\n"
        "타인에게 양도할 수 없습니다.\n"
        "중도 해지 시 위약금 10%를 공제하고 환불합니다."
    )
    cs = read_clauses(text)
    assert [c["title"] for c in cs] == ["사용 기한", "연장·정지", "양도", "환불·해지"]
    assert (
        cs[0]["text"] == "결제일로부터 1년 이내 사용 가능하며 기한이 지나면 잔여 횟수는 소멸됩니다."
    )
    assert [c["clause_id"] for c in cs] == ["u1", "u2", "u3", "u4"]
    assert not any("결제금액" in c["text"] for c in cs)


def test_apply_keeps_written_expiry_and_flags_conflict():
    draft = {
        "contract": {"signed_on": "2026-03-15", "expires_on": "2026-12-31"},
        "payment": {"paid_on": "2026-03-15"},
    }
    notes = apply_to_draft(draft, "결제일로부터 1년 이내 사용")
    assert draft["contract"]["expires_on"] == "2026-12-31"
    assert any("달라요" in n for n in notes)


SKIN = """맑은피부과 시술권 영수증
업체명: 맑은피부과 강남점
상품명: 레이저 토닝 10회권
총 횟수: 10회
결제 금액: 1,200,000원
결제일: 2026.03.15
결제방식: 카드 일시불
결제일로부터 1년 이내 사용 가능합니다. 기한이 지나면 잔여 횟수는 소멸됩니다.
타인에게 양도할 수 없습니다.
"""


def test_extract_fields_fills_expiry_and_clauses():
    d, warnings = extract_fields(SKIN)
    assert d["contract"]["expires_on"] == "2027-03-15"
    assert [c["title"] for c in d["contract"]["clauses"]] == ["사용 기한", "사용 기한", "양도"]
    assert any("계산값" in w for w in warnings)


def test_extract_fields_range_uses_end_date():
    d, _ = extract_fields("상품명: 10회권\n유효기간: 2026.01.01 ~ 2026.12.31\n")
    assert d["contract"]["expires_on"] == "2026-12-31"


def test_upload_then_confirm_keeps_rules(client):
    app.state.allow_incomplete = True
    up = client.post(
        "/api/passes/intake/uploads", files={"file": ("skin.pdf", SKIN.encode(), "application/pdf")}
    )
    assert up.status_code == 201, up.text
    intake = up.json()
    assert intake["draft"]["contract"]["expires_on"] == "2027-03-15"
    assert any("계산값" in w for w in intake["warnings"])
    # 화면 폼은 clauses 칸이 없어 contract 일부만 보낸다 → 초안의 조항은 남아야 한다
    r = client.post(
        f"/api/passes/intake/{intake['intake_id']}/confirm",
        json={
            "contract": {
                "product_name": "레이저 토닝 10회권",
                "total_sessions": 10,
                "price": 1_200_000,
                "signed_on": "2026-03-15",
                "expires_on": "2027-03-15",
            }
        },
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["contract"]["expires_on"] == "2027-03-15"
    assert [c["clause_id"] for c in p["contract"]["clauses"]] == ["u1", "u2", "u3"]
    assert p["contract"]["clauses"][2]["text"] == "타인에게 양도할 수 없습니다."
