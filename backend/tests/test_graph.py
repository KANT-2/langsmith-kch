"""S01 그래프 (LangGraph) — 노드 구성, AI 분류, 실패 시 규칙 대체."""

import asyncio

import pytest
from langchain_core.runnables import RunnableLambda

from app.graph import notice_graph
from app.graph.classify import (
    ClassifiedBy,
    LLMClassifier,
    make_classifier,
    quote_in_body,
    rule_classifier,
)
from app.main import app
from app.schemas import NoticeType
from tests.test_flow import CLOSURE, notice


def fake_model(**out):
    """모델 대신: 받은 메시지를 기록하고 정해진 분류를 돌려준다."""
    seen: list = []

    def call(messages):
        seen.append(messages)
        if isinstance(out.get("error"), Exception):
            raise out["error"]
        return {k: v for k, v in out.items() if k != "error"}

    return LLMClassifier(RunnableLambda(call)), seen


def records(c, case_id):
    return [r["message"] for r in c.get("/api/records", params={"case_id": case_id}).json()]


def test_graph_has_s01_nodes_in_order():
    nodes = list(notice_graph.GRAPH.get_graph().nodes)
    assert nodes[1:-1] == notice_graph.ORDER  # __start__ … __end__


def test_s01_ai_classification_drives_action(client):
    clf, seen = fake_model(
        notice_type="closure", is_official=True, evidence_quote="12월 15일부로 운영을 종료합니다"
    )
    app.state.classifier = clf
    out = notice(client)
    case = out["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2
    assert case["classification"]["evidence_quote"] == "12월 15일부로 운영을 종료합니다"
    assert "공지 분류: closure (AI)" in records(client, out["case_id"])
    # 공지 본문은 <notice> 안의 데이터로만 넘긴다
    assert len(seen) == 1 and f"<notice>\n{CLOSURE}\n</notice>" == seen[0][1][1]


def test_ai_classification_is_used_not_rules(client):
    """규칙이면 '종료'로 closure인 글을 모델이 휴업으로 읽으면 그 결과를 쓴다 (분류는 모델 몫)."""
    clf, _ = fake_model(notice_type="suspension", is_official=True, evidence_quote="운영을 종료")
    app.state.classifier = clf
    case = notice(client)["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["short_suspension_no_impact"])


@pytest.mark.parametrize(
    "out",
    [
        {"error": RuntimeError("timeout")},  # 호출 실패
        {"notice_type": "closure", "is_official": True},  # 형식 오류 (근거 없음)
        {"notice_type": "closure", "is_official": True, "evidence_quote": "원문에 없는 문장"},
        {"notice_type": "closure", "is_official": True, "evidence_quote": "   "},
    ],
)
def test_ai_failure_falls_back_to_rules_and_records_it(client, out):
    clf, _ = fake_model(**out)
    app.state.classifier = clf
    o = notice(client)
    assert o["case"]["decision"] == "ACTION"  # 규칙 분류로 S01 그대로
    assert "공지 분류: closure (규칙 (AI 분류 실패))" in records(client, o["case_id"])


def test_no_key_uses_rules_without_model():
    assert make_classifier("", "gpt-4o-mini") is rule_classifier


def test_key_builds_llm_classifier_without_calling_it():
    assert isinstance(make_classifier("sk-test-not-real", "gpt-4o-mini"), LLMClassifier)


def test_rule_classifier_marks_source():
    cls, by = asyncio.run(rule_classifier(CLOSURE))
    assert (cls.notice_type, by) == (NoticeType.CLOSURE, ClassifiedBy.RULES)


def test_quote_check_ignores_spacing_only():
    assert quote_in_body("운영을종료", "운영을 종료합니다")
    assert not quote_in_body("폐업합니다", "운영을 종료합니다")
    assert not quote_in_body("", "아무 공지")
