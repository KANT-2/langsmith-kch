"""맡긴 일(목표) — 작업 위임·지속 추적·재계획 필수 테스트 (지시서 7-7, 1~15번).

16번(브라우저 상태 전이)은 docs/pm/qa/browser-goal-claude/ 기록.
모든 '진행 상태'는 실제 저장소 관측과 실제 도구 실행 결과에서 나온다는 것을 확인한다.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.approval.store import now
from app.main import app
from app.tasks import lifecycle as lc
from tests.test_deep_agents_main import FakeSearcher, RecordingModel, _ai, _call, _task
from tests.test_flow import CLOSURE, notice
from tests.test_session import new_registry, registry  # noqa: F401 — 세션 격리 fixture

KST = ZoneInfo("Asia/Seoul")


def _store():
    from app.api.deps import get_store

    return app.dependency_overrides[get_store]()


def _action_case(client) -> dict:
    return notice(client)["case"]


def _goal(client, case_id, **kw) -> dict:
    r = client.post("/api/goals", json={"case_id": case_id, **kw})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _step(goal, kind) -> dict:
    return next(s for s in goal["steps"] if s["kind"] == kind)


def _approve_all(client, goal):
    for did in goal["approval"]["draft_ids"]:
        r = client.post(f"/api/drafts/{did}/approve")
        assert r.status_code in (200, 201), r.text


def _plan_refund(client, case_id, day: str):
    r = client.put(f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": day})
    assert r.status_code == 200, r.text


def _answer(client, case_id, response, amount=None):
    body = {"response": response, **({"received_amount": amount} if amount else {})}
    r = client.post(f"/api/cases/{case_id}/refund-check", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _ask_overdue(client):
    """예정일 경과 확인 요청을 만든다(기존 환불 점검 경로)."""
    later = (datetime.now(KST) + timedelta(days=40)).isoformat()
    assert client.post("/api/passes/refund-checks", json={"as_of": later}).status_code == 200


# 1 · 2 ------------------------------------------------------------------


def test_create_goal_saves_plan_and_runs_real_tools(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    assert g["plan_version"] == 1 and [s["kind"] for s in g["steps"]] == list(lc.BASE_PLAN)
    contract = _step(g, "confirm_contract")
    assert contract["status"] == "done"
    assert [e["tool"] for e in contract["evidence"]] == [
        "get_contract",
        "get_payments",
        "get_usage",
    ]
    assert contract["result"]["total_sessions"] == 40 and contract["result"]["unused_value"]
    ev = _step(g, "search_evidence")
    assert ev["status"] == "done" and ev["result"]["citations"] and ev["result"]["read_ok"]
    assert {e["tool"] for e in ev["evidence"]} == {"search_rules", "read_source"}
    # 키 없는 환경: 하위 에이전트 검토는 성공으로 꾸미지 않고 건너뜀으로 기록
    assert _step(g, "agent_review")["status"] == "skipped"
    assert g["status"] == "waiting_approval" and g["needs_approval"] is True
    # 저장된 목표를 다시 읽어도 같다 (영속 저장)
    again = client.get(f"/api/goals/{g['goal_id']}").json()
    assert again["steps"] == g["steps"] and again["version"] >= 1


def test_deep_agents_subagents_are_delegated_when_model_present(client):
    case = _action_case(client)
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 40회"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c2"),
            _ai("환불 조항"),
            _task("request_writer", "t3"),
            _ai("요청서 방향"),
            _ai("요약: 카드사·센터 두 경로로 요청해요"),
        ]
    )
    app.state.goal_agent_model = model
    try:
        g = _goal(client, case["case_id"])
    finally:
        app.state.goal_agent_model = None
    review = _step(g, "agent_review")
    assert review["status"] == "done", review
    assert review["result"]["delegations"] == 3
    assert set(review["result"]["verified_reads"]) >= {"get_contract", "read_source"}
    assert g["planner"] == {"kind": "deep_agents", "model_calls": 1}


# 3 -------------------------------------------------------------------------


def test_hold_case_blocks_request_and_goal_waits_for_person(client):
    r = client.post(
        "/api/notices",
        json={"pass_id": "pass-a", "body": CLOSURE, "channel": "manual"},  # 출처 미확인 → HOLD
    )
    case = client.get(r.json()["case_url"]).json()
    assert case["decision"] == "HOLD"
    g = _goal(client, case["case_id"])
    assert _step(g, "prepare_request")["status"] == "blocked"
    assert g["status"] == "on_hold" and not g["approval"]["draft_ids"]
    assert client.get("/api/outbox").json() == []


# 4 · 12 ---------------------------------------------------------------------


def test_no_send_without_user_approval_then_full_refund_completes(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    for _ in range(3):  # 여러 번 다시 확인해도 에이전트가 승인·발송하지 않는다
        g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert client.get("/api/outbox").json() == [] and g["status"] == "waiting_approval"
    _approve_all(client, g)
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert _step(g, "await_approval")["status"] == "done"
    assert g["status"] == "waiting_external"  # 환불 예정일 기다림
    _plan_refund(client, case["case_id"], "2027-01-10")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["next_check_on"] == "2027-01-10"
    _ask_overdue(client)
    _answer(client, case["case_id"], "received")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["status"] == "completed" and g["completed_at"]
    # 12: 완료 후 tick·advance는 아무것도 하지 않고 새 알림도 없다
    before = len(client.get("/api/notifications").json()["items"])
    store = _store()
    lc.advance_all(store, as_of=now() + timedelta(days=3))
    assert client.post(f"/api/goals/{g['goal_id']}/advance").json()["updated_at"] == g["updated_at"]
    assert len(client.get("/api/notifications").json()["items"]) == before


# 5 · 6 ------------------------------------------------------------------------


def _sent_goal(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    _approve_all(client, g)
    _plan_refund(client, case["case_id"], "2027-01-10")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    return case, g


def test_partial_refund_replans_with_recalculated_balance(client):
    case, g = _sent_goal(client)
    _ask_overdue(client)
    _answer(client, case["case_id"], "partial", 300_000)
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["plan_version"] == 2 and g["status"] == "partial"
    assert "누적 300,000원" in g["replan_reasons"][-1]["reason"]
    track = _step(g, "track_refund")
    assert track["result"]["received"] == 300_000 and track["result"]["remaining"] > 0
    # 끝난 단계(계약 확인·승인)는 다시 하지 않는다
    assert _step(g, "confirm_contract")["attempts"] == 1
    assert _step(g, "await_approval")["status"] == "done"


def test_refund_date_change_updates_plan(client):
    case, g = _sent_goal(client)
    _plan_refund(client, case["case_id"], "2027-02-15")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["plan_version"] == 2 and g["next_check_on"] == "2027-02-15"
    assert "2027-01-10 → 2027-02-15" in g["replan_reasons"][-1]["reason"]


# 7 -----------------------------------------------------------------------------


def test_no_response_prepares_follow_up_and_waits_for_approval(client):
    case, g = _sent_goal(client)
    _ask_overdue(client)
    _answer(client, case["case_id"], "not_received")
    outbox_before = len(client.get("/api/outbox").json())
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    follow = _step(g, "prepare_follow_up")
    assert follow["status"] == "waiting_approval" and follow["result"]["draft_id"]
    assert g["status"] == "waiting_approval"
    assert len(client.get("/api/outbox").json()) == outbox_before  # 준비만, 발송 없음


# 8 -----------------------------------------------------------------------------


def test_duplicate_trigger_and_same_observation_do_not_rerun(client, monkeypatch):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    calls = []
    real = lc._run_tool
    monkeypatch.setattr(lc, "_run_tool", lambda *a, **k: calls.append(a[1]) or real(*a, **k))
    store = _store()
    lc.advance(store, g["goal_id"], now=now(), trigger="tick:2027-01-01")
    lc.advance(store, g["goal_id"], now=now(), trigger="tick:2027-01-01")
    client.post(f"/api/goals/{g['goal_id']}/advance")
    assert calls == []  # 같은 관측·같은 trigger → 도구 재실행 없음
    # 같은 사건으로 다시 맡겨도 새 목표를 만들지 않는다
    assert _goal(client, case["case_id"])["goal_id"] == g["goal_id"]
    assert len(client.get("/api/goals").json()) == 1


# 9 -----------------------------------------------------------------------------


def test_restart_recovers_unfinished_goal_on_postgres(new_pg_store):
    """Postgres: 목표를 만든 뒤 '재시작'(같은 세션의 새 PgStore)해도 저장된 상태에서 이어 간다."""
    from fastapi.testclient import TestClient

    from app.api.deps import get_store
    from tests.test_flow import user

    first = new_pg_store("s-goal-restart")
    first.save_pass(user("pass-a"))
    app.dependency_overrides[get_store] = lambda: first
    app.state.step_delay, app.state.allow_incomplete = 0, True
    try:
        with TestClient(app) as c:
            case = notice(c)["case"]
            g = _goal(c, case["case_id"])
            assert g["status"] == "waiting_approval"
            _approve_all(c, g)
        restarted = new_pg_store("s-goal-restart")  # 프로세스 재시작 뒤 새 객체
        assert restarted is not first
        out = lc.advance(restarted, g["goal_id"], now=now())
        assert _step(out, "await_approval")["status"] == "done"
        assert _step(out, "confirm_contract")["attempts"] == 1  # 끝난 단계는 다시 안 함
        assert out["status"] == "waiting_external"
    finally:
        app.dependency_overrides.pop(get_store, None)


# 10 · 13 ------------------------------------------------------------------------


def test_cancel_stops_all_further_execution(client, monkeypatch):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    assert client.post(f"/api/goals/{g['goal_id']}/cancel").json()["status"] == "cancelled"
    monkeypatch.setattr(lc, "_exec_step", lambda *a, **k: pytest.fail("cancelled goal ran"))
    client.post(f"/api/goals/{g['goal_id']}/advance")
    lc.advance_all(_store(), as_of=now() + timedelta(days=1))
    assert client.get(f"/api/goals/{g['goal_id']}").json()["status"] == "cancelled"
    assert client.post(f"/api/goals/{g['goal_id']}/resume").status_code == 409


def test_pause_and_resume(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    assert client.post(f"/api/goals/{g['goal_id']}/pause").json()["status"] == "paused"
    _approve_all(client, g)
    assert client.post(f"/api/goals/{g['goal_id']}/advance").json()["status"] == "paused"
    out = client.post(f"/api/goals/{g['goal_id']}/resume").json()
    assert _step(out, "await_approval")["status"] == "done"


def test_correction_replans_and_invalidates_previous_approval(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    old_drafts = list(g["approval"]["draft_ids"])
    r = client.post(
        "/api/notices",
        json={
            "pass_id": "pass-a",
            "body": "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.",
            "source_trust": "official",
            "corrects_notice_id": case["notice_id"],
        },
    )
    assert r.status_code in (200, 202), r.text
    client.get(r.json()["case_url"])
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["plan_version"] == 2 and len(g["case_ids"]) == 2
    assert "정정 공지" in g["replan_reasons"][-1]["reason"]
    assert not set(old_drafts) & set(g["approval"]["draft_ids"])  # 이전 초안 승인은 쓰지 않음


# 11 ------------------------------------------------------------------------------


def test_owner_isolation(registry):  # noqa: F811 — test_session의 fixture
    from tests.test_session import finished_case, guest

    a, b = guest(), guest()
    case = finished_case(a)
    g = a.post("/api/goals", json={"case_id": case["case_id"]}).json()
    assert b.get(f"/api/goals/{g['goal_id']}").status_code == 404
    assert b.get("/api/goals").json() == []
    assert b.post("/api/goals", json={"case_id": case["case_id"]}).status_code == 404
    assert b.post(f"/api/goals/{g['goal_id']}/cancel").status_code == 404


# 14 ------------------------------------------------------------------------------


def test_tool_failure_recovers_safely(client, monkeypatch):
    case = _action_case(client)
    real = lc._run_tool
    boom = {"n": 0}

    def flaky(tools, name, args, audit):
        if name == "search_rules" and boom["n"] < 1:
            boom["n"] += 1
            raise TimeoutError("search down")
        return real(tools, name, args, audit)

    monkeypatch.setattr(lc, "_run_tool", flaky)
    g = _goal(client, case["case_id"])
    ev = _step(g, "search_evidence")
    assert ev["status"] == "failed" and "TimeoutError" in ev["error"]
    assert _step(g, "prepare_request")["status"] == "pending"  # 실패 뒤 다음 단계로 넘어가지 않음
    assert client.get("/api/outbox").json() == []
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()  # 한 번 더 시도해 회복
    assert _step(g, "search_evidence")["status"] == "done" and g["status"] == "waiting_approval"


def test_repeated_tool_failure_puts_goal_on_hold(client, monkeypatch):
    case = _action_case(client)

    def always(tools, name, args, audit):
        if name == "search_rules":
            raise TimeoutError("down")
        return tools[name].invoke(args)

    monkeypatch.setattr(lc, "_run_tool", always)
    g = _goal(client, case["case_id"])
    store = _store()
    lc.advance(store, g["goal_id"], now=now(), trigger="retry-1")
    out = client.get(f"/api/goals/{g['goal_id']}").json()
    assert out["status"] == "on_hold" and _step(out, "search_evidence")["attempts"] == 2


# 15 ------------------------------------------------------------------------------


def test_model_called_once_per_plan_and_never_by_scheduler(client):
    case = _action_case(client)
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c2"),
            _ai("근거"),
            _task("request_writer", "t3"),
            _ai("방향"),
            _ai("요약"),
        ]
    )
    app.state.goal_agent_model = model
    try:
        g = _goal(client, case["case_id"])
        for _ in range(3):
            client.post(f"/api/goals/{g['goal_id']}/advance")
        lc.advance_all(_store(), as_of=now() + timedelta(days=1))
    finally:
        app.state.goal_agent_model = None
    out = client.get(f"/api/goals/{g['goal_id']}").json()
    assert out["planner"]["model_calls"] == 1
    assert _step(out, "agent_review")["attempts"] == 1


def test_searcher_fixture_is_available():
    assert FakeSearcher().search("x")["results"]
