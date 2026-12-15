"""공용 스키마 계약 테스트. 예제 JSON은 tests/fixtures (사용자 A, 운영 종료 공지)."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.schemas import (
    EXPORTED_MODELS,
    Case,
    Decision,
    GuaranteeStatus,
    MoneySummary,
    Notice,
    NoticeClassification,
    Pass,
    PaymentMethod,
    ProgressStep,
    ReasonCode,
    RequestWriterInput,
    RequestWriterOutput,
    Route,
)
from app.schemas.export import OUT_DIR, build, dump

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


def test_unknown_counts_are_representable_and_reported():
    """S04: 회차를 못 읽어도 Pass는 만들어지고, missing_amount_inputs로 HOLD 근거가 된다."""
    data = load("pass_user_a.json")
    data["contract"]["total_sessions"] = None
    data["usage"]["used_sessions"] = None
    p = Pass.model_validate(data)
    assert p.missing_amount_inputs() == ["contract.total_sessions", "usage.used_sessions"]
    assert Pass.model_validate(load("pass_user_a.json")).missing_amount_inputs() == []


def test_counts_cannot_be_silently_omitted():
    """모름은 null로 명시해야 한다. 키를 빼면 에러 (모르는 걸 잊은 것과 구분)."""
    data = load("pass_user_a.json")
    del data["usage"]["used_sessions"]
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


def test_guarantee_defaults_to_unknown_not_false():
    data = load("pass_user_a.json")
    del data["contract"]["prepayment_guarantee"]
    assert Pass.model_validate(data).contract.prepayment_guarantee is GuaranteeStatus.UNKNOWN
    data["contract"]["has_prepayment_guarantee"] = False  # 옛 필드 이름은 거부
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


def _res(kind, route, settles_all=False, at="2026-12-20T10:00:00+09:00"):
    return {"kind": kind, "route": route, "settles_all": settles_all, "recorded_at": at}


def test_partial_resolution_leaves_other_routes_open():
    """리뷰 003 R2 반례: 카드 할부만 멈췄어도 센터 미이용분 요청은 남는다."""
    data = load("pass_user_a.json")
    data["resolutions"] = [_res("installment_stopped", "card_company")]
    p = Pass.model_validate(data)
    assert not p.is_settled()
    assert p.resolved_routes() == {Route.CARD_COMPANY}


def test_settled_only_when_explicitly_marked():
    data = load("pass_user_a.json")
    data["resolutions"] = [_res("refund_received", "business")]  # 일부 환급일 수 있음
    assert not Pass.model_validate(data).is_settled()
    data["resolutions"] = [_res("refund_received", "business", settles_all=True)]
    assert Pass.model_validate(data).is_settled()


def test_claim_filed_is_in_progress_not_resolved():
    data = load("pass_user_a.json")
    data["resolutions"] = [_res("claim_filed", "card_company")]
    p = Pass.model_validate(data)
    assert p.filed_routes() == {Route.CARD_COMPANY} and p.resolved_routes() == set()
    data["resolutions"] = [_res("claim_filed", "card_company", settles_all=True)]
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "refund_received", "recorded_at": "2026-12-20T10:00:00+09:00"},  # 경로 없음
        _res("request_draft", "business"),  # 없는 값
    ],
)
def test_resolution_needs_route_and_known_kind(bad):
    data = load("pass_user_a.json")
    data["resolutions"] = [bad]
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


def test_missing_amount_inputs_ignores_clause_gaps():
    """환불 조항이 없어도 금액 입력은 다 있다. 조항 누락 HOLD는 verify 담당 (범위 분리)."""
    data = load("pass_user_a.json")
    data["contract"]["clauses"] = []
    assert Pass.model_validate(data).missing_amount_inputs() == []


def test_money_cannot_be_negative():
    with pytest.raises(ValidationError):
        MoneySummary(unused_value=-1)
    with pytest.raises(ValidationError):
        MoneySummary(remaining_sessions=-3)


# --- JSON Schema (docs/schemas/*.schema.json) ---


def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(build()[name])


def test_exported_schema_accepts_valid_fixtures():
    assert list(validator("Pass").iter_errors(load("pass_user_a.json"))) == []
    assert list(validator("Notice").iter_errors(load("notice_closure.json"))) == []


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("Pass", {"pass_id": 17, "extra": "x"}),  # 리뷰 003 반례
        ("Pass", {**load("pass_user_a.json"), "typo": 1}),
        ("Notice", {**load("notice_closure.json"), "channel": "email"}),
        (
            "NoticeClassification",
            {"notice_type": "closed", "is_official": True, "evidence_quote": "x"},
        ),
    ],
)
def test_exported_schema_rejects_invalid(name, bad):
    assert list(validator(name).iter_errors(bad)), f"{name}이 잘못된 데이터를 통과시킴"


def test_json_schema_checks_shape_only_pydantic_checks_consistency():
    """앞뒤 관계(이용 > 총 회차 등)는 JSON Schema로는 못 잡는다. 최종 검사는 Pydantic."""
    data = load("pass_user_a.json")
    data["usage"]["used_sessions"] = 99
    assert list(validator("Pass").iter_errors(data)) == []
    with pytest.raises(ValidationError):
        Pass.model_validate(data)


def test_committed_json_schemas_are_up_to_date():
    """docs/schemas/가 코드와 다르면 실패.

    다시 내보내기: cd backend && uv run python -m app.schemas.export
    """
    expected = build()
    files = {p.name.removesuffix(".schema.json"): p for p in OUT_DIR.glob("*.schema.json")}
    assert set(files) == {m.__name__ for m in EXPORTED_MODELS}
    for name, path in files.items():
        assert path.read_text(encoding="utf-8") == dump(expected[name]), name


def _case(**kw):
    base = dict(
        case_id="case-1",
        pass_id="pass-a",
        notice_id="n-closure-1",
        decision="ACTION",
        reasons=["closure_with_remaining"],
        summary="운영 종료 공지를 확인했어요",
        created_at="2026-12-14T19:31:00+09:00",
    )
    return Case.model_validate({**base, **kw})


def test_writer_output_must_pick_given_citations_and_routes():
    cite = {
        "citation_id": "cit-1",
        "source_id": "installment_act",
        "article": "제16조",
        "quote": "…",
    }
    given = RequestWriterInput(
        case=_case(),
        pass_record=Pass.model_validate(load("pass_user_a.json")),
        routes=["card_company", "business"],
        citations=[cite],
    )
    ok = RequestWriterOutput.model_validate(
        {"drafts": [{"route": "business", "title": "t", "body": "b", "citation_ids": ["cit-1"]}]}
    )
    assert ok.unknown_citation_ids(given) == set() and ok.unexpected_routes(given) == set()
    bad = RequestWriterOutput.model_validate(
        {"drafts": [{"route": "guarantor", "title": "t", "body": "b", "citation_ids": ["cit-9"]}]}
    )
    assert bad.unknown_citation_ids(given) == {"cit-9"}
    assert bad.unexpected_routes(given) == {Route.GUARANTOR}


def test_progress_has_done_and_error():
    assert {s.value for s in ProgressStep} >= {"case.done", "case.error"}
