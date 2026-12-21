import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest

from app.approval.store import now
from app.tasks import lifecycle as lc
from app.tasks.insights import priority
from tests.test_goal_lifecycle import _action_case, _goal, _store
from tests.test_session import finished_case, guest, new_registry, registry  # noqa: F401

EXPECTED = json.loads((Path(__file__).parents[2] / "eval/followup/decision.json").read_text())


@pytest.mark.parametrize("i", range(len(EXPECTED)))
def test_decision(client, i):
    row = client.get("/api/decision-lab").json()["rows"][i]
    assert [row["decision"], row["route"]] == EXPECTED[i]
    if i == 2:
        assert row["goal"] is None
    assert not _store().list_outbox()


def setup_goal(client):
    g = _goal(client, _action_case(client)["case_id"])
    return (
        "/api/goals/" + g["goal_id"],
        g,
        dict(
            version=g["version"],
            confirmed=True,
            read=True,
            search=True,
            prepare=True,
            track=True,
            notify=False,
            retry=False,
            until=None,
        ),
    )


@pytest.mark.parametrize("key", ["read", "search", "prepare", "track"])
def test_revoke(client, key):
    """1222 지시: 권한 하나를 끄면 그 권한이 필요한 단계만 막고, 허용된 일은 계속한다.

    (#91 첫 구현은 어떤 권한이든 끄면 목표 전체를 멈췄다. 이 테스트가 그 동작을 대체한다.)
    """
    url, g, body = setup_goal(client)
    body[key] = False
    changed = client.put(url + "/limits", json=body).json()
    assert changed["status"] != "paused"  # 전체 정지 아님
    assert client.put(url + "/limits", json=body).status_code == 409  # 버전 검사 유지
    for did in g["approval"]["draft_ids"]:
        client.post(f"/api/drafts/{did}/approve")
    after = client.post(url + "/advance").json()
    blocked = [s for s in after["steps"] if s["status"] == "blocked"]
    if key == "track":
        # 승인 확인(허용)은 진행되고, 추적 단계에서만 멈춘다
        assert [s["kind"] for s in blocked] == ["track_refund"] and after["status"] == "on_hold"
        assert next(s for s in after["steps"] if s["kind"] == "await_approval")["status"] == "done"
    else:
        # 이미 끝난 조회·검색·준비 단계는 다시 하지 않으므로 막힐 단계가 없다
        assert blocked == [] and after["status"] == "waiting_external"
    body.update(version=after["version"], **{key: True})
    restored = client.put(url + "/limits", json=body).json()
    resumed = client.post(url + "/advance").json()
    assert resumed["status"] == "waiting_external", (restored["status"], resumed["status"])
    assert not [s for s in resumed["steps"] if s["status"] == "blocked"]


def test_revoked_permission_blocks_only_steps_that_need_it_from_the_start(client):
    """처음부터 '요청서 준비'를 끄면 조회·검색은 하고 요청서는 만들지 않는다."""
    case = _action_case(client)
    g = client.post("/api/goals", json={"case_id": case["case_id"], "start_paused": True}).json()
    url = "/api/goals/" + g["goal_id"]
    body = dict(
        version=g["version"],
        confirmed=True,
        read=True,
        search=True,
        prepare=False,
        track=True,
        notify=False,
        retry=False,
        until=None,
    )
    client.put(url + "/limits", json=body)
    out = client.post(url + "/resume").json()
    kinds = {s["kind"]: s["status"] for s in out["steps"]}
    assert kinds["confirm_contract"] == "done" and kinds["search_evidence"] == "done"
    assert kinds["prepare_request"] == "blocked" and out["status"] == "on_hold"
    assert not out["approval"]["draft_ids"] and not _store().list_outbox()


@pytest.mark.parametrize(
    "change",
    [{"confirmed": False}, {"confirmed": 1}, {"send": True}, {"retry": 2}, {"until": "invalid"}],
)
def test_invalid_limits(client, change):
    url, g, body = setup_goal(client)
    assert client.put(url + "/limits", json=body | change).status_code == 422
    assert client.get(url).json() == g


def test_60_days(client):
    url, g, body = setup_goal(client)
    t = now()
    body["until"] = t.date().isoformat()
    assert client.put(url + "/limits", json=body).json()["status"] != "paused"
    for day in range(60):
        lc.advance_all(_store(), as_of=t + timedelta(days=day))
    result = client.get(url).json()
    assert result["status"] == "paused"
    assert result["report"] == g["report"]
    assert result["report"]["skipped"] >= 1 and result["report"]["calls"] >= 5
    assert not _store().list_outbox()


def test_race(client):
    url, g, body = setup_goal(client)
    store = _store()

    def change(_):
        try:
            lc.set_limits(
                store,
                g["goal_id"],
                body["version"],
                {k: v for k, v in body.items() if k not in ("version", "confirmed")},
                now(),
            )
            return 200
        except lc.GoalError as e:
            return e.status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(change, range(2))) == [200, 409]


def test_priority():
    g = dict(status="waiting_external", needs_approval=False, next_check_on=None)
    today = now().date()
    values = [
        g | dict(status="paused"),
        g,
        g | dict(needs_approval=True),
        g | dict(next_check_on=str(today)),
    ]
    assert sorted(values, key=lambda x: priority(x, today)) == values[::-1]


def test_other_owner(registry):  # noqa: F811
    a, b = guest(), guest()
    g = _goal(a, finished_case(a)["case_id"])
    body = dict(
        version=g["version"],
        confirmed=True,
        read=True,
        search=True,
        prepare=True,
        track=False,
        notify=False,
        retry=False,
        until=None,
    )
    assert b.put("/api/goals/" + g["goal_id"] + "/limits", json=body).status_code == 404


def test_partial_approval_even_after_schedule_change(client):
    from tests.test_goal_lifecycle import _plan_refund

    url, g, _ = setup_goal(client)
    ids = g["approval"]["draft_ids"]
    assert len(ids) > 1
    assert client.post(f"/api/drafts/{ids[0]}/approve").is_success
    for day in ["2027-01-04", "2027-01-05"]:
        _plan_refund(client, g["case_ids"][-1], day)
        result = client.post(url + "/advance").json()
        assert result["status"] == "waiting_approval"
        assert result["approval"]["approved_draft_ids"] == ids[:1]
        assert len(client.get("/api/outbox").json()) == 1


def test_reply_check_without_promised_date(client):
    from tests.test_goal_lifecycle import _approve_all

    url, g, _ = setup_goal(client)
    _approve_all(client, g)
    t = now()
    store = _store()
    before = len(store.list_outbox())
    first = lc.advance(store, g["goal_id"], now=t)
    assert first["next_check_on"] == str(t.date() + timedelta(days=7))
    for day in (6, 7, 31, 60):
        lc.advance_all(store, as_of=t + timedelta(days=day))
        result = client.get(url).json()
        assert result["reply_check"]["asked"] == (day >= 7)
        assert result["status"] == "waiting_external"
        assert len(store.list_outbox()) == before
    assert sum("업체 답변" in h["message"] for h in result["history"]) == 1


def test_start_paused_before_first_tool(client):
    case = _action_case(client)
    g = client.post("/api/goals", json={"case_id": case["case_id"], "start_paused": True}).json()
    assert g["status"] == "paused" and g["report"]["calls"] == 0
    lc.advance_all(_store(), as_of=now())
    url = "/api/goals/" + g["goal_id"]
    assert client.get(url).json() == g
    assert client.post(url + "/resume").json()["report"]["calls"] >= 5


def test_pg_limits_survive_store_restart(new_pg_store, client):
    _, g, body = setup_goal(client)
    store = new_pg_store("limits-owner")
    version = lc._save(store, g, 0)
    limits = {k: v for k, v in body.items() if k not in ("version", "confirmed")}
    limits["track"] = False
    lc.set_limits(store, g["goal_id"], version, limits, now())
    restored = new_pg_store("limits-owner")
    out = lc.advance(restored, g["goal_id"], now=now())
    assert out["limits"]["track"] is False  # 재시작 뒤에도 권한 설정 유지
    assert all(s["status"] != "done" for s in out["steps"] if s["kind"] == "track_refund")
    assert lc.get_goal(new_pg_store("different-owner"), g["goal_id"]) is None
