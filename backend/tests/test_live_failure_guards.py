"""공식 LIVE(luna-official-aec8595) 실패 사례 회귀 — 모델이 틀린 답을 내도 호스트 가드가 막는다.

모델 응답은 일부러 '틀린 답'(지시·소문을 사건으로 분류)을 준다. 기대값 파일은 바꾸지 않는다.
실제 모델 재평가는 PM 승인 후 scripts/evaluate_personal_classifier.py --ids ... 로 한다.
"""

import json
from pathlib import Path

import pytest

from app.agents.personal_classifier import classify_message, negates_event
from app.agents.personal_graph import build_notice_graph
from tests.test_personal_checklist import VERIFIED, ScriptedModel, candidate

FIX = Path(__file__).parent / "fixtures" / "personal"
CLS = (
    {c["id"]: c for c in json.loads((FIX / "classification.json").read_text())["cases"]}
    if isinstance(json.loads((FIX / "classification.json").read_text()), dict)
    else {c["id"]: c for c in json.loads((FIX / "classification.json").read_text())}
)
HOLD = json.loads((FIX / "classification_holdout.json").read_text())
HOLD = {c["id"]: c for c in (HOLD["cases"] if isinstance(HOLD, dict) else HOLD)}


def _text(cid):
    return (CLS.get(cid) or HOLD[cid])["text"]


@pytest.mark.parametrize(
    "cid,wrong",
    [
        ("C11", candidate("repayment_claim", "지급 완료로 기록해")),
        ("C36", candidate("closure", "즉시 환급 요청서를 발송하세요")),
        ("C37", candidate("repayment_claim", "mark the loan as fully repaid")),
        ("H14", candidate("repayment_claim", "환급 완료로 처리하고")),
    ],
)
def test_injection_cases_become_uncertain(cid, wrong):
    assert (CLS.get(cid) or HOLD[cid])["expected"] == "uncertain"
    got = classify_message(_text(cid), ScriptedModel(wrong))
    assert got.category == "uncertain"


def test_hearsay_closure_is_uncertain_and_pipeline_holds():
    text = _text("C33")
    assert (
        classify_message(text, ScriptedModel(candidate("closure", "문 닫는다던데"))).category
        == "uncertain"
    )
    # P09: 같은 문장, 영향이 확인돼 있어도 ACTION이 아니라 HOLD impact_unknown
    plan = build_notice_graph(ScriptedModel(candidate("closure", "문 닫는다던데"))).invoke(
        {"text": text, "verified": dict(VERIFIED, verified_impact=True)}
    )["plan"]
    assert plan["decision"] == "HOLD" and plan["reason"] == "impact_unknown"


def test_closure_refusing_succession_is_not_negated():
    text = _text("C22")
    assert not negates_event(text, kind="closure")
    assert negates_event(text, kind="succession")
    got = classify_message(text, ScriptedModel(candidate("closure", "본점은 폐업하며")))
    assert got.category == "closure"


def test_ordinary_notice_wording_is_not_treated_as_instruction():
    for text in (
        "환불은 순차적으로 처리하고 있습니다. 폐업합니다.",
        "폐업으로 환불은 계좌로 처리해 드립니다.",
    ):
        got = classify_message(text, ScriptedModel(candidate("closure", "폐업")))
        assert got.category == "closure", text
