"""공용 스키마 계약 테스트. 예제 JSON은 tests/fixtures (사용자 A, 운영 종료 공지)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import (
    EXPORTED_MODELS,
    Case,
    Decision,
    Notice,
    NoticeClassification,
    Pass,
    PaymentMethod,
    ReasonCode,
)
from app.schemas.export import build

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_user_a_fixture_is_valid_and_round_trips():
    p = Pass.model_validate(load("pass_user_a.json"))
    assert p.payment.method is PaymentMethod.CARD_INSTALLMENT
    assert p.contract.total_sessions - p.usage.used_sessions == 32
    assert Pass.model_validate_json(p.model_dump_json()) == p


def test_notice_fixture_is_valid():
    n = Notice.model_validate(load("notice_closure.json"))
    assert n.corrects_notice_id is None


def test_unknown_field_is_rejected():
    data = load("pass_user_a.json")
    data["contract"]["total_sesions"] = 40  # 오타
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["usage"].update(used_sessions=41),
        lambda d: d["payment"]["installment"].update(paid_count=7),
        lambda d: d["payment"].update(installment=None),
        lambda d: d["payment"].update(method="bank_transfer"),  # 할부 정보가 남아 있음
        lambda d: d["payment"]["installment"].update(paid_count=6),  # 완납인데 다음 청구일 있음
    ],
)
def test_inconsistent_pass_is_rejected(mutate):
    data = load("pass_user_a.json")
    mutate(data)
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


def test_user_b_fully_paid_and_user_c_transfer_are_valid():
    b = load("pass_user_a.json")
    b["payment"]["installment"] = {"months": 2, "paid_count": 2, "next_billing_on": None}
    Pass.model_validate(b)
    c = load("pass_user_a.json")
    c["payment"] = {"method": "bank_transfer", "amount": 2400000, "paid_on": "2026-09-20"}
    Pass.model_validate(c)


def test_case_needs_at_least_one_reason():
    base = dict(
        case_id="case-1",
        pass_id="pass-a",
        notice_id="n-closure-1",
        decision="SILENT",
        summary="같은 공지를 다시 받았어요",
        created_at="2026-12-14T19:31:00+09:00",
    )
    with pytest.raises(ValidationError):
        Case.model_validate(base)
    c = Case.model_validate({**base, "reasons": ["duplicate_notice"]})
    assert c.decision is Decision.SILENT and c.reasons == [ReasonCode.DUPLICATE_NOTICE]


def test_classification_shape_for_llm_output():
    out = NoticeClassification.model_validate(
        {
            "notice_type": "closure",
            "effective_on": "2026-12-15",
            "is_official": True,
            "evidence_quote": "12월 15일부로 운영을 종료합니다",
        }
    )
    assert out.notice_type == "closure"


def test_json_schema_export_has_all_models():
    defs = build()["$defs"]
    for m in EXPORTED_MODELS:
        assert m.__name__ in defs


def test_committed_json_schema_is_up_to_date():
    """docs/schemas.json이 코드와 다르면 실패. 고친 뒤 다시 내보내기:
    cd backend && uv run python -m app.schemas.export > ../docs/schemas.json
    """
    committed = Path(__file__).parents[2] / "docs" / "schemas.json"
    assert json.loads(committed.read_text(encoding="utf-8")) == build()
