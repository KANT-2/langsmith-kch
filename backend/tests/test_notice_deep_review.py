"""폐업 공지 흐름의 Deep Agents 교차 검토 (app/graph/notice_graph.py deep_review).

가짜 모델만 쓴다 (네트워크·키 없음). 검토는 낮추기만 한다:
성공하면 판정·요청서는 그대로, 실패하면 요청서 없이 HOLD(execution_failed).
"""

from app.graph.notice_graph import DEEP_REVIEW_DOC
from app.main import app
from tests.test_deep_agents_main import FakeSearcher, RecordingModel, _ai, _call, _task
from tests.test_flow import drafts, notice


def _review(case_id: str):
    hit = app.state.store.get_doc(DEEP_REVIEW_DOC, case_id)
    return hit[1] if hit else None


def _records(client, case_id: str) -> list[str]:
    return [r["message"] for r in client.get("/api/records").json() if r.get("case_id") == case_id]


def test_without_model_review_is_skipped_and_decision_unchanged(client, monkeypatch):
    monkeypatch.setattr(app.state, "main_model", None, raising=False)
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"
    assert set(drafts(client, case["case_id"])) >= {"business"}
    assert _review(case["case_id"]) is None
    assert any("Deep Agents 검토: 모델 키가 없어" in m for m in _records(client, case["case_id"]))


def test_review_delegates_to_three_roles_and_keeps_action(client, monkeypatch):
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _call("get_payments", {}, "c2"),
            _call("get_usage", {}, "c3"),
            _ai("계약 확인: 40회 중 32회 남음"),
            _task("rules_researcher", "t2"),
            _call("search_rules", {"query": "환불"}, "c4"),
            _call("read_source", {"article_id": "a1"}, "c5"),
            _ai("근거: 할부거래법 제16조 원문 확인"),
            _task("request_writer", "t3"),
            _ai("요청서 미리보기와 증빙 목록 준비"),
            _ai("요약: 계약·근거·요청서 미리보기를 확인했어요."),
        ]
    )
    monkeypatch.setattr(app.state, "main_model", model, raising=False)
    monkeypatch.setattr(app.state.evidence, "searcher", lambda: FakeSearcher())
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"
    assert set(drafts(client, case["case_id"])) >= {"business"}
    report = _review(case["case_id"])
    assert report["status"] == "done" and report["delegations"] == 3
    assert report["tools"].count("task") == 3
    assert "요약" in report["answer"]
    msgs = _records(client, case["case_id"])
    assert any("하위 역할 3번 위임" in m and "판정은 바꾸지 않음" in m for m in msgs)


def test_review_failure_holds_without_drafts(client, monkeypatch):
    # 빈 응답 → run_main_agent가 실패로 닫는다 → 요청서 없이 HOLD
    model = RecordingModel(responses=[_ai("")])
    monkeypatch.setattr(app.state, "main_model", model, raising=False)
    case = notice(client)["case"]
    assert case["decision"] == "HOLD"
    assert case["reasons"] == ["execution_failed"]
    assert drafts(client, case["case_id"]) == {}
    assert client.get("/api/outbox").json() == []
    assert _review(case["case_id"])["status"] == "failed"


def test_review_never_runs_for_hold_or_silent_paths(client, monkeypatch):
    model = RecordingModel(responses=[_ai("호출되면 안 돼요")])
    monkeypatch.setattr(app.state, "main_model", model, raising=False)
    # 커뮤니티 글만 있는 소문은 근거 부족 HOLD → 검토 전에 끝난다
    case = notice(client, body="연남점 문 닫는대요", source_trust="community")["case"]
    assert case["decision"] == "HOLD"
    assert _review(case["case_id"]) is None
