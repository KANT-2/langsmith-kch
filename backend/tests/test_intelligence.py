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
    url, g, body = setup_goal(client)
    body[key] = False
    paused = client.put(url + "/limits", json=body).json()
    assert paused["status"] == "paused"
    assert client.post(url + "/resume").status_code == 409
    assert client.post(url + "/advance").json() == paused
    assert client.put(url + "/limits", json=body).status_code == 409
    body.update(version=paused["version"])
    body[key] = True
    assert client.put(url + "/limits", json=body).json()["status"] == "paused"
    assert client.post(url + "/resume").status_code == 200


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
    assert lc.advance(restored, g["goal_id"], now=now())["status"] == "paused"
    assert lc.get_goal(new_pg_store("different-owner"), g["goal_id"]) is None
