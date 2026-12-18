"""S01 그래프 (LangGraph) — 노드 구성, AI 분류, 실패 시 규칙 대체."""

import asyncio

import pytest
from langchain_core.runnables import RunnableLambda

from app.graph import classify, notice_graph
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
    """규칙이면 '종료'로 closure인 글을 모델이 기타로 읽으면 그 결과를 쓴다 (분류는 모델 몫)."""
    clf, _ = fake_model(notice_type="other", is_official=True, evidence_quote="연남점입니다")
    app.state.classifier = clf
    case = notice(client)["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["not_relevant"])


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


NEGATED = [
    "공지: 정상 운영합니다. 폐업하지 않습니다.",  # 리뷰 010 반례 그대로
    "폐업하지 않습니다. 정상 운영합니다.",
    "A필라테스 연남점은 운영을 종료하지 않고 계속 운영합니다.",
    "연남점 폐업 소문은 사실이 아닙니다.",
    "회원권 승계 예정 없습니다.",
]


@pytest.mark.parametrize("body", NEGATED)
def test_r010_negated_closure_is_hold_with_rules(client, body):
    """리뷰 010: 단어 규칙이 '폐업'을 보고 종료로 읽어도 부정문이면 요청서 없이 확인 질문."""
    case = notice(client, body=body)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["classification_uncertain"]), body
    assert case["draft_ids"] == []


@pytest.mark.parametrize("body", NEGATED)
def test_r010_negated_closure_is_hold_even_if_model_says_closure(client, body):
    """모델이 종료라고 하고 근거도 그럴듯해도, 본문이 부정문이면 HOLD."""
    word = next(w for w in ("폐업", "종료", "승계") if w in body)
    clf, _ = fake_model(notice_type="closure", is_official=True, evidence_quote=word)
    app.state.classifier = clf
    case = notice(client, body=body)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["classification_uncertain"]), body


def test_r010_short_unrelated_quote_is_rejected(client):
    """리뷰 010 반례: 원문에 있는 아무 낱말('공지')을 근거로 closure라고 하면 버리고 규칙으로."""
    clf, _ = fake_model(notice_type="closure", is_official=True, evidence_quote="공지")
    app.state.classifier = clf
    o = notice(client, body="공지: 1월부터 1회 이용료가 7만 원으로 오릅니다.")
    assert (o["case"]["decision"], o["case"]["reasons"]) == ("SILENT", ["not_relevant"])
    assert "공지 분류: other (규칙 (AI 분류 실패))" in records(client, o["case_id"])


def test_r010_negated_notice_keeps_pending_drafts(client):
    first = notice(client)["case"]
    pending = first["draft_ids"]
    assert notice(client, body="폐업하지 않습니다. 정상 운영합니다.")["case"]["decision"] == "HOLD"
    for draft_id in pending:
        assert client.get(f"/api/drafts/{draft_id}").json()["status"] == "pending_approval"


@pytest.mark.parametrize(
    "body",
    [
        CLOSURE,
        "12월 15일부로 운영을 종료합니다. 남은 회차 환불은 따로 안내드립니다.",
        "폐업합니다. 그동안 이용해 주셔서 감사합니다.",
    ],
)
def test_r010_plain_closure_still_action(client, body):
    assert notice(client, body=body)["case"]["decision"] == "ACTION", body


# ── S01-V06: 작성기가 재작성 한도까지 실패하면 HOLD, 승인·발송 차단 ─────────


def failing_writer(inp):
    from app.graph.writer import WriterOutcome

    return WriterOutcome(ok=False, output=None, issues=["금액 불일치", "인용 없음"], attempts=3)


@pytest.mark.parametrize(
    "writer",
    [
        failing_writer,
        lambda inp: (_ for _ in ()).throw(TimeoutError()),  # 작성기 예외
        lambda inp: None,  # 엉뚱한 반환
    ],
)
def test_v06_writer_failure_is_hold_without_drafts(client, writer):
    app.state.writer = writer
    try:
        o = notice(client)
    finally:
        del app.state.writer
    case = o["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["execution_failed"])
    assert case["draft_ids"] == [] and case["checklist"]
    assert client.get("/api/outbox").json() == []


def test_v06_records_attempts_and_issues(client):
    app.state.writer = failing_writer
    try:
        o = notice(client)
    finally:
        del app.state.writer
    assert "요청서 작성 실패 (3회): 금액 불일치; 인용 없음" in records(client, o["case_id"])


def test_v06_writer_output_with_wrong_routes_is_rejected(client):
    from app.graph.writer import WriterOutcome, template_writer

    def drops_a_route(inp):
        out = template_writer(inp).output
        return WriterOutcome(ok=True, output=out.model_copy(update={"drafts": out.drafts[:1]}))

    app.state.writer = drops_a_route
    try:
        case = notice(client)["case"]
    finally:
        del app.state.writer
    assert (case["decision"], case["reasons"]) == ("HOLD", ["execution_failed"])


def test_v06_async_writer_success_is_used(client):
    from app.graph.writer import template_writer

    async def custom(inp):
        res = template_writer(inp)
        d0 = res.output.drafts[0].model_copy(update={"title": "작성기 제목"})
        res.output = res.output.model_copy(update={"drafts": [d0, *res.output.drafts[1:]]})
        return res

    app.state.writer = custom
    try:
        case = notice(client)["case"]
    finally:
        del app.state.writer
    assert case["decision"] == "ACTION"
    titles = [client.get(f"/api/drafts/{i}").json()["title"] for i in case["draft_ids"]]
    assert "작성기 제목" in titles


# ── 리뷰 010 재리뷰: 부정문 누락·종료 표현 누락 양쪽 ─────────────────────
NEGATED_MORE = [
    "폐업 계획은 현재로서는 전혀 없습니다",  # 재리뷰 반례 1
    "폐업 예정은 전혀 없습니다",
    "종료하지 않을 예정입니다",
    "운영 종료 계획이 현재 전혀 없음을 알려드립니다",
    "문을 닫지 않습니다",
    "종료되지 않습니다",
    "폐업설은 오보입니다",
    "폐업할 생각은 없어요",
    "폐업은 결코 하지 않을 것입니다",  # 재리뷰 2 반례
    "문 닫을 일 없습니다",  # 재리뷰 2 반례
    "운영 종료는 검토한 적 없습니다",  # 재리뷰 2 반례
    "폐업을 검토 중입니다",
    "정말 폐업하나요?",
    "폐업 소문이 돌고 있으나 정상 운영합니다",
    "사실무근인 폐업설에 대해 알려드립니다",
    # 보수적 HOLD: 같은 절에서 종료 뒤에 다른 부정이 붙으면 확정하지 않는다 (요청서보다 확인 질문)
    "운영 종료 후 남은 회원권 승계는 없습니다",
    # 재리뷰 3 반례: 전해 들은 말을 부인하는 공지
    "폐업한다는 소식은 허위입니다",
    "폐업한다는 말은 거짓입니다",
    "폐업했다고 알려진 내용은 낭설입니다",
    "영업을 종료한다는 기사가 나왔으나 확인 중입니다",
    "폐업이란 이야기가 돌고 있어 안내드립니다",
    # 의도된 HOLD: 확정됐다는 말만 있고 어느 쪽인지 없음 (요청서를 낼 근거가 아님)
    "폐업 여부는 확정되었습니다",
    # 재리뷰 4: 종료 결정이 더는 유효하지 않음 (철회·번복·취소·연기), 전언
    "폐업 결정을 철회합니다. 계속 영업합니다",
    "운영 종료 결정을 번복하게 되었습니다",
    "폐업을 취소하고 정상 영업합니다",
    "운영 종료 일정은 연기되었습니다",
    "폐업한다고들 합니다",
    # 재리뷰 5: 결정 취소, 대상이 불명확한 종료 (SILENT로 놓치지도, 확정하지도 않음)
    "폐업 결정을 취소합니다",
    # 대상이 없는 종료는 확정하지 않음 (재리뷰 5 원칙으로 이전 ACTION에서 바뀜)
    "종료 예정이며 환불 계획은 없습니다",
    "종료 계획을 보류합니다",
    "12월 31일부로 종료합니다",
    "부득이하게 종료하게 되었습니다",
    # 자체 검증 12/18: 종료인지 일정 변경인지 모름 → SILENT도 확정도 아닌 HOLD
    "센터를 12월 31일까지만 운영합니다",
    "12월 31일 이후 수업은 진행되지 않습니다",
    # 지난 계획: 종료하려다 바뀜
    "폐업 예정이었으나 인수자가 나타나 계속 운영합니다",
    # 재리뷰 6: 철회 앞 부사, 정상 운영 선언
    "폐업 결정을 전면 철회합니다. 정상 운영합니다.",
    "폐업 결정을 공식적으로 취소합니다",
    "폐업 안내를 드렸으나 계속 영업하겠습니다",
    # 운영 중단은 일시일 수 있어 HOLD (SILENT 아님)
    "센터 운영을 중단합니다",
    "운영을 무기한 중단합니다",
    "영업을 완전히 중단합니다",
]
CLOSURE_MORE = [
    "더 이상 운영하지 않습니다",  # 재리뷰 반례 2
    # 재리뷰 4: '정말'의 '말', '말씀'은 부정 표지가 아니다. 종료 뒤 환불 안내의 '취소'도 아니다
    "12월 31일 운영을 종료하게 되어 정말 죄송합니다",
    "12월 31일부로 운영 종료됨을 말씀드립니다",
    "폐업에 따라 수강 취소 및 환불을 안내드립니다",
    "모든 수업 예약이 마감되고 센터 운영을 종료합니다",
    # 재리뷰 5: 대상 앞의 다른 낱말(예약)·날짜에 흔들리지 않음. 청약 철회 안내는 종료 공지의 일부
    "마지막 예약 후 센터 운영을 종료합니다",
    "본 센터는 12월 31일부로 종료됩니다",
    "폐업합니다. 청약 철회 절차를 안내합니다",
    "할인 이벤트 종료와 함께 센터 운영도 12월 31일에 종료합니다",
    "센터 운영 기간이 12월 31일로 종료됩니다",
    # 재리뷰 6: 영구 중단·재개 없음·폐쇄, '…까지는 정상 운영'은 종료 공지의 일부
    "본 센터는 12월 31일부로 운영을 영구 중단합니다. 재개하지 않습니다.",
    "센터를 영구 폐쇄합니다",
    "12월 31일까지는 정상 운영합니다. 이후 폐업합니다",
    "영업을 마칩니다. 그동안 감사했습니다",
    "문을 닫게 되었습니다. 환불은 없습니다",
    "운영을 종료하며 더 이상 수업은 진행하지 않습니다",
    "12월 15일부로 폐점합니다. 남은 회차 보상은 없습니다",
    "운영을 종료하게 되었고, 환불 계획은 추후 안내합니다",
    "더 이상 수업을 진행할 수 없게 되었습니다",
    "폐업으로 인해 더 이상 수업이 없습니다",  # 절의 마지막 종료 표현 뒤만 봄
    "어쩔 수 없이 폐업합니다",  # 표현 앞의 '없'은 보지 않음
    "영업 종료 후 정상 운영 중인 인근 지점을 이용하세요",  # 재리뷰 2: 다른 지점 안내
    "더 이상 이용하실 수 없습니다",
]


@pytest.mark.parametrize("body", NEGATED_MORE)
def test_r010b_negated_closure_is_hold(client, body):
    assert classify.negated(body)
    case = notice(client, body=body)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["classification_uncertain"]), body
    assert case["draft_ids"] == []


@pytest.mark.parametrize("body", CLOSURE_MORE)
def test_r010b_closure_wordings_are_action(client, body):
    assert classify.classify_rules(body).notice_type == "closure", body
    assert not classify.negated(body), body
    assert notice(client, body=body)["case"]["decision"] == "ACTION", body


@pytest.mark.parametrize(
    "body",
    [
        "더 이상 운영하지 않습니다",
        "영업을 마칩니다",
        "마지막 예약 후 센터 운영을 종료합니다",  # 재리뷰 5: 모델이 맞게 분류하면 검증기도 받음
        "본 센터는 12월 31일부로 운영을 영구 중단합니다. 재개하지 않습니다.",  # 재리뷰 6
    ],
)
def test_r010b_model_quote_with_new_closure_wording_is_accepted(client, body):
    clf, _ = fake_model(notice_type="closure", is_official=True, evidence_quote=body)
    app.state.classifier = clf
    o = notice(client, body=body)
    assert o["case"]["decision"] == "ACTION"
    assert "공지 분류: closure (AI)" in records(client, o["case_id"])


def test_r010b_transfer_negation_only_for_transfer(client):
    assert classify.negated("회원권 승계 예정 없습니다.", NoticeType.TRANSFER)
    assert not classify.negated("회원권 승계 예정 없습니다.", NoticeType.CLOSURE)


@pytest.mark.parametrize(
    "body",
    [
        "더 이상 주차 이용이 불가합니다",
        "더 이상 현금 결제는 받지 않습니다",
        "정상 운영합니다",
        # 재리뷰 4: 무엇이 끝나는가. 업체 운영이 아닌 것의 종료·마감
        "여름 할인 이벤트가 종료됩니다",
        "신규 회원 모집이 마감되었습니다",
        "주차장 공사가 종료되었습니다",
        "할인 이벤트가 12월 31일에 종료됩니다",  # 재리뷰 5: 대상과 종료 사이 날짜
        "할인 이벤트는 오늘로 종료됩니다",
        "회원 이벤트 기간이 종료되었습니다",  # '기간' 앞 낱말이 대상
    ],
)
def test_r010c_other_restrictions_are_not_closure(client, body):
    """재리뷰 2: 다른 대상의 이용 제한은 종료가 아니다."""
    assert classify.classify_rules(body).notice_type == "other", body
    assert notice(client, body=body)["case"]["decision"] == "SILENT", body
