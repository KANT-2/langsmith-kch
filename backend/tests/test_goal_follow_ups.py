"""후속 요청 2·3차와 상한, 답변 확인 정책 설정 (05-05·QA '임시 7일 정책 명시·설정 가능')."""

from datetime import timedelta

from app.approval.store import now
from app.tasks import lifecycle as lc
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


def _sent_goal(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    _approve_all(client, g)
    _plan_refund(client, case["case_id"], "2027-01-10")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    return case, g


def _approve_follow_up(client, g):
    did = _step(g, "prepare_follow_up")["result"]["draft_id"]
    assert client.post(f"/api/drafts/{did}/approve").status_code in (200, 201)
    return did


def test_second_and_third_follow_up_then_stop_with_dispute_routes(client):
    case, g = _sent_goal(client)
    gid = g["goal_id"]
    _ask_overdue(client)
    _answer(client, case["case_id"], "not_received")
    g = client.post(f"/api/goals/{gid}/advance").json()
    drafts = [_approve_follow_up(client, g)]
    g = client.post(f"/api/goals/{gid}/advance").json()
    assert _step(g, "prepare_follow_up")["status"] == "done" and g["follow_ups_sent"] == 1
    store = _store()
    t = now()
    for round_no in (2, 3):
        t += timedelta(days=8)  # 간격(기본 7일) 지남, 여전히 미입금
        g = lc.advance(store, gid, now=t)
        assert (
            g["follow_ups"] == round_no
            and _step(g, "prepare_follow_up")["status"] == "waiting_approval"
        )
        assert f"{round_no}차 후속" in g["replan_reasons"][-1]["reason"]
        drafts.append(_approve_follow_up(client, lc.view(g)))
        g = lc.advance(store, gid, now=t)
    assert len(set(drafts)) == 3  # 회차마다 새 초안·새 승인
    t += timedelta(days=8)
    g = lc.advance(store, gid, now=t)  # 상한(3회) 도달 → 더 만들지 않음
    follow = _step(g, "prepare_follow_up")
    assert follow["status"] == "blocked" and "1372" in follow["error"]
    assert g["status"] == "on_hold" and g["follow_ups"] == 3
    outbox = len(client.get("/api/outbox").json())
    g = lc.advance(store, gid, now=t + timedelta(days=30))
    assert len(client.get("/api/outbox").json()) == outbox  # 4차 없음


def test_no_new_round_before_gap(client):
    case, g = _sent_goal(client)
    _ask_overdue(client)
    _answer(client, case["case_id"], "not_received")
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    _approve_follow_up(client, g)
    client.post(f"/api/goals/{g['goal_id']}/advance")
    g = lc.advance(_store(), g["goal_id"], now=now() + timedelta(days=3))
    assert g.get("follow_ups", 1) == 1


def test_reply_policy_is_explicit_and_configurable(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    _approve_all(client, g)
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["policy"] == {"reply_days": 7, "max_follow_ups": 3, "follow_up_gap_days": 7}
    first = g["next_check_on"]
    r = client.put(
        f"/api/goals/{g['goal_id']}/policy",
        json={
            "version": g["version"],
            "reply_days": 3,
            "max_follow_ups": 1,
            "follow_up_gap_days": 5,
        },
    )
    assert r.status_code == 200, r.text
    g2 = r.json()
    assert g2["policy"]["reply_days"] == 3 and g2["next_check_on"] < first
    stale = client.put(
        f"/api/goals/{g['goal_id']}/policy",
        json={
            "version": g["version"],
            "reply_days": 5,
            "max_follow_ups": 1,
            "follow_up_gap_days": 5,
        },
    )
    assert stale.status_code == 409
    bad = client.put(
        f"/api/goals/{g['goal_id']}/policy",
        json={
            "version": g2["version"],
            "reply_days": 0,
            "max_follow_ups": 9,
            "follow_up_gap_days": 1,
        },
    )
    assert bad.status_code == 422
