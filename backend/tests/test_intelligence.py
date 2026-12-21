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
