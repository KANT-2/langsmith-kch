"""맡긴 일 평가 세트 (지시서 Deep Agents·목표 — 20개 이상) + 동시성 + 60일 tick 모의.

각 시나리오는 '실제 API 사건 순서 → 기대 종착 상태'다. 모델 없이(stub) 실행하므로
하위 에이전트 검토는 skipped로 남고, 그 사실 자체를 기대값에 넣는다(성공으로 꾸미지 않음).
LIVE 하위 에이전트 관측은 scripts/run_goal_live.py (PM 키·승인 필요).
"""

import threading
from datetime import timedelta

import pytest

from app.approval.store import now
from app.tasks import lifecycle as lc
from tests.test_flow import CLOSURE
from tests.test_goal_lifecycle import (
    _action_case,
    _answer,
    _approve_all,
    _ask_overdue,
    _goal,
    _plan_refund,
    _step,
    _store,
)

CORRECTION = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


def _adv(client, g):
    return client.post(f"/api/goals/{g['goal_id']}/advance").json()


def _correct(client, case):
    r = client.post(
        "/api/notices",
        json={
            "pass_id": "pass-a",
            "body": CORRECTION,
            "source_trust": "official",
            "corrects_notice_id": case["notice_id"],
        },
    )
    client.get(r.json()["case_url"])


OPS = {
    "approve": lambda c, case, g, *a: _approve_all(c, g),
    "plan": lambda c, case, g, day: _plan_refund(c, case["case_id"], day),
    "overdue": lambda c, case, g: _ask_overdue(c),
    "answer": lambda c, case, g, resp, amt=None: _answer(c, case["case_id"], resp, amt),
    "correct": lambda c, case, g: _correct(c, case),
    "pause": lambda c, case, g: c.post(f"/api/goals/{g['goal_id']}/pause"),
    "resume": lambda c, case, g: c.post(f"/api/goals/{g['goal_id']}/resume"),
    "cancel": lambda c, case, g: c.post(f"/api/goals/{g['goal_id']}/cancel"),
}

# (id, 사건 순서, 기대 status, 기대 plan_version, 기대 outbox 건수)
SCENARIOS = [
    ("G01-create", [], "waiting_approval", 1, 0),
    ("G02-readvance-no-send", ["adv", "adv", "adv"], "waiting_approval", 1, 0),
    ("G03-approve", [("approve",)], "waiting_external", 1, 2),
    ("G04-approve-plan", [("approve",), ("plan", "2027-01-10")], "waiting_external", 1, 2),
    (
        "G05-full-refund",
        [("approve",), ("plan", "2027-01-10"), ("overdue",), ("answer", "received")],
        "completed",
        1,
        2,
    ),
    (
        "G06-partial",
        [("approve",), ("plan", "2027-01-10"), ("overdue",), ("answer", "partial", 300_000)],
        "partial",
        2,
        2,
    ),
    (
        "G07-partial-then-rest",
        [
            ("approve",),
            ("plan", "2027-01-10"),
            ("overdue",),
            ("answer", "partial", 300_000),
            ("overdue",),
            ("answer", "received"),
        ],
        "completed",
        2,
        2,
    ),
    (
        "G08-not-received",
        [("approve",), ("plan", "2027-01-10"), ("overdue",), ("answer", "not_received")],
        "waiting_approval",
        2,
        2,
    ),
    (
        "G09-date-change",
        [("approve",), ("plan", "2027-01-10"), ("plan", "2027-02-15")],
        "waiting_external",
        2,
        2,
    ),
    ("G10-correction-before-approval", [("correct",)], None, 2, 0),
    ("G11-pause", [("pause",)], "paused", 1, 0),
    ("G12-pause-approve-stays-paused", [("pause",), ("approve",)], "paused", 1, 2),
    ("G13-pause-resume", [("pause",), ("approve",), ("resume",)], "waiting_external", 1, 2),
    ("G14-cancel", [("cancel",)], "cancelled", 1, 0),
    ("G15-cancel-then-approve", [("cancel",), ("approve",)], "cancelled", 1, 2),
    (
        "G16-completed-readvance",
        [("approve",), ("plan", "2027-01-10"), ("overdue",), ("answer", "received"), "adv", "adv"],
        "completed",
        1,
        2,
    ),
    (
        "G17-double-date-change",
        [("approve",), ("plan", "2027-01-10"), ("plan", "2027-02-15"), ("plan", "2027-03-01")],
        "waiting_external",
        3,
        2,
    ),
    (
        "G18-not-received-then-received",
        [
            ("approve",),
            ("plan", "2027-01-10"),
            ("overdue",),
            ("answer", "not_received"),
            ("overdue",),
            ("answer", "received"),
        ],
        "completed",
        2,
        2,
    ),
]


@pytest.mark.parametrize("sid,events,status,plan,outbox", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_goal_scenario(client, sid, events, status, plan, outbox):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    for ev in events:
        if ev != "adv":
            OPS[ev[0]](client, case, g, *ev[1:])
        g = _adv(client, g)
    if status is not None:
        assert g["status"] == status, (sid, g["status"], g.get("replan_reasons"))
    assert g["plan_version"] == plan, (sid, g["plan_version"])
    assert len(client.get("/api/outbox").json()) == outbox
    # 모든 시나리오 공통: 모델 없이 하위 에이전트 검토를 성공으로 꾸미지 않는다
    assert _step(g, "agent_review")["status"] in ("skipped", "pending")


def test_g19_hold_case_never_drafts(client):
    r = client.post(
        "/api/notices", json={"pass_id": "pass-a", "body": CLOSURE, "channel": "manual"}
    )
    case = client.get(r.json()["case_url"]).json()
    g = _goal(client, case["case_id"])
    for _ in range(3):
        g = _adv(client, g)
    assert g["status"] == "on_hold" and not g["approval"]["draft_ids"]
    assert client.get("/api/outbox").json() == []


def test_g20_correction_after_approval_does_not_reuse_old_approval(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    old = set(g["approval"]["draft_ids"])
    _correct(client, case)
    g = _adv(client, g)
    assert g["plan_version"] == 2 and not old & set(g["approval"]["draft_ids"])
    assert client.get("/api/outbox").json() == []


def test_g21_goal_id_and_plan_version_reach_trace_metadata(client, monkeypatch):
    """agent_review 실행 시 LangSmith 설정에 goal_id·plan_version·step·goal 태그가 실린다."""
    from app.agents import main_agent
    from app.main import app
    from tests.test_deep_agents_main import RecordingModel, _ai

    seen = {}
    real = main_agent.run_main_agent

    def spy(agent, *a, **k):
        seen.update(agent.trace_config)
        return real(agent, *a, **k)

    monkeypatch.setattr(main_agent, "run_main_agent", spy)
    app.state.goal_agent_model = RecordingModel(responses=[_ai("요약")])
    try:
        g = _goal(client, _action_case(client)["case_id"])
    finally:
        app.state.goal_agent_model = None
    md = seen.get("metadata") or {}
    assert md.get("goal_id") == g["goal_id"] and md.get("plan_version") == 1
    assert md.get("step") == "agent_review" and f"goal:{g['goal_id']}" in seen.get("tags", [])


# ── 동시성 ───────────────────────────────────────────────────────────────


def test_g22_concurrent_advance_same_instance_is_serialized(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    _approve_all(client, g)
    store = _store()
    errors, outs = [], []

    def run():
        try:
            outs.append(lc.advance(store, g["goal_id"], now=now()))
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=run) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    final = client.get(f"/api/goals/{g['goal_id']}").json()
    assert final["status"] == "waiting_external"
    assert _step(final, "confirm_contract")["attempts"] == 1  # 끝난 단계 재실행 없음
    assert len(client.get("/api/outbox").json()) == 2  # 동시 진행이 발송을 늘리지 않는다
    items = client.get("/api/notifications").json()["items"]
    keys = [n.get("notification_id") or n.get("id") for n in items]
    assert None not in keys and len(keys) == len(set(keys))  # 알림 중복 없음


def test_g23_multi_instance_race_on_postgres(new_pg_store):
    """두 프로세스(같은 세션의 PgStore 두 개)가 동시에 advance해도 버전 충돌로 한쪽만 기록한다."""
    from fastapi.testclient import TestClient

    from app.api.deps import get_store
    from app.main import app
    from tests.test_flow import notice, user

    a = new_pg_store("s-goal-race")
    a.save_pass(user("pass-a"))
    app.dependency_overrides[get_store] = lambda: a
    app.state.step_delay, app.state.allow_incomplete = 0, True
    try:
        with TestClient(app) as c:
            case = notice(c)["case"]
            g = _goal(c, case["case_id"])
            _approve_all(c, g)
        b = new_pg_store("s-goal-race")
        results, errors = [], []

        def run(store):
            try:
                results.append(lc.advance(store, g["goal_id"], now=now()))
            except Exception as e:  # noqa: BLE001
                errors.append(type(e).__name__)

        ts = [threading.Thread(target=run, args=(s,)) for s in (a, b, a, b)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        # 잃어버린 갱신 없음: 최종 상태는 한 번 진행된 결과, 실패는 버전 충돌로만
        assert set(errors) <= {"VersionConflict", "GoalError"}
        version, final = lc.get_goal(b, g["goal_id"])
        assert final["status"] == "waiting_external"
        assert _step(final, "confirm_contract")["attempts"] == 1
    finally:
        app.dependency_overrides.pop(get_store, None)


# ── 60일 tick 모의 ────────────────────────────────────────────────────────


def test_g24_sixty_day_tick_simulation(client, monkeypatch):
    """60일 동안 하루 한 번 tick: 모델 호출 0, 같은 날 두 번 돌려도 변화 없음, 알림 폭주 없음."""
    calls = {"model": 0}
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    _approve_all(client, g)
    _plan_refund(client, case["case_id"], "2027-01-10")
    store = _store()
    start = now()
    changes = []
    for d in range(60):
        day = start + timedelta(days=d)
        out1 = lc.advance_all(store, as_of=day, model_factory=lambda: calls.__setitem__("model", 1))
        out2 = lc.advance_all(store, as_of=day)
        changes.append(out1["goals_changed"])
        assert out2["goals_changed"] == 0  # 같은 날 두 번째 tick은 무시
    assert calls["model"] == 0  # 계획이 있는 목표에 tick은 모델을 부르지 않는다
    final = client.get(f"/api/goals/{g['goal_id']}").json()
    assert final["status"] == "waiting_external"
    _, raw = lc.get_goal(store, g["goal_id"])
    assert len(raw["triggers_seen"]) <= 50  # 최근 50개만 보관 (무한 증가 없음)
    notes = [
        n for n in client.get("/api/notifications").json()["items"] if n["code"] in ("N25", "N26")
    ]
    assert len(notes) <= 3, [n["code"] for n in notes]
    assert len(client.get("/api/outbox").json()) == 2
