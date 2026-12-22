"""F. 사용자 피드백 기반 개인화 — 이력·재노출 제한·기억 수정/삭제·중단/복구·격리·현재 사실 우선."""

from __future__ import annotations

from datetime import date

import pytest

from app.approval.store import InMemoryStore
from app.personal import service as personal
from app.v15 import feedback as fb
from tests._v15_helpers import client_for
from tests.test_flow import user


@pytest.fixture
def ctx():
    with client_for([user("pass-a")]) as (c, store):
        yield c, store


def _rec(pass_id="pass-a", kind="deadline_action"):
    return {
        "recommendation_id": f"rec-{pass_id}-{kind}-2026-12-22",
        "pass_id": pass_id,
        "kind": kind,
        "suggestion": "pause_or_extension",
        "why": "만료 위험이 커요",
    }


def test_feedback_history_and_repeat_rejection_ladder():
    store = InMemoryStore()
    rec = _rec()
    r1 = fb.record_feedback(
        store,
        recommendation_id=rec["recommendation_id"],
        pass_id="pass-a",
        action="rejected",
        note="지금은 안 해요",
        at=fb.now_kst().replace(year=2026, month=12, day=1),
    )
    assert r1["consecutive_rejections"] == 1
    assert r1["hidden_until"].startswith("2026-12-08")
    assert [h["action"] for h in r1["history"]] == ["rejected"]
    # 7일 안 → 숨김, 지나면 다시 보임
    kept, reason = fb.filter_recommendation(store, rec, as_of=date(2026, 12, 3))
    assert kept is None and reason == "rejected_cooldown"
    kept, _ = fb.filter_recommendation(store, rec, as_of=date(2026, 12, 8))
    assert kept is not None and kept["pass_id"] == "pass-a"

    # 두 번째 연속 거절 → 30일
    r2 = fb.record_feedback(
        store,
        recommendation_id=rec["recommendation_id"],
        pass_id="pass-a",
        action="rejected",
        at=fb.now_kst().replace(year=2026, month=12, day=10),
    )
    assert r2["consecutive_rejections"] == 2
    assert r2["hidden_until"].startswith("2027-01-09")

    # 세 번째 → 조건이 바뀔 때까지 숨김
    r3 = fb.record_feedback(
        store,
        recommendation_id=rec["recommendation_id"],
        pass_id="pass-a",
        action="rejected",
        at=fb.now_kst().replace(year=2026, month=12, day=12),
    )
    assert r3["hidden_until"] is None
    kept, reason = fb.filter_recommendation(store, rec, as_of=date(2027, 6, 1))
    assert kept is None and reason == "repeatedly_rejected"

    # 수정하면 다시 보이고 수정값을 쓴다
    fb.record_feedback(
        store,
        recommendation_id=rec["recommendation_id"],
        pass_id="pass-a",
        action="edited",
        edited_value="주말에 업체에 연장 문의",
        at=fb.now_kst().replace(year=2026, month=12, day=13),
    )
    kept, _ = fb.filter_recommendation(store, rec, as_of=date(2026, 12, 13))
    assert kept["edited"] is True and kept["suggestion"] == "주말에 업체에 연장 문의"
    assert kept["suggestion_original"] == "pause_or_extension"

    # 다른 종류의 추천은 별개로 보인다
    other = _rec(kind="other_kind")
    kept, _ = fb.filter_recommendation(store, other, as_of=date(2026, 6, 1))
    assert kept is not None

    with pytest.raises(fb.FeedbackError) as e:
        fb.record_feedback(store, recommendation_id="r", pass_id="pass-a", action="edited")
    assert e.value.code == "edited_value_required"
    with pytest.raises(fb.FeedbackError):
        fb.record_feedback(store, recommendation_id="r", pass_id="pass-a", action="liked")


def test_feedback_api_and_no_hidden_learning_into_memory(ctx):
    client, store = ctx
    r = client.post(
        "/api/recommendations/feedback",
        json={
            "recommendation_id": "rec-pass-a-deadline_action-2026-12-22",
            "pass_id": "pass-a",
            "action": "accepted",
            "note": "좋아요",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["last_action"] == "accepted"
    # 피드백·수정값이 기억으로 자동 학습되지 않는다
    assert personal.list_memories(store) == []
    client.post(
        "/api/recommendations/feedback",
        json={
            "recommendation_id": "rec-pass-a-x",
            "pass_id": "pass-a",
            "action": "edited",
            "edited_value": "제가 원하는 건 연장이에요",
        },
    )
    assert personal.list_memories(store) == []
    summary = client.get("/api/recommendations/feedback").json()
    assert summary["actions"] == {"accepted": 1, "rejected": 0, "edited": 1}
    assert summary["total_recommendations"] == 2
    got = client.get("/api/recommendations/feedback/rec-pass-a-x").json()
    assert got["edited_value"] == "제가 원하는 건 연장이에요"


def test_memory_edit_and_delete_take_effect_immediately(ctx):
    client, store = ctx
    # AI 가 만든 미확인 기억은 판단에 쓰이지 않는다
    ai = client.post("/api/memories", json={"content": "주말 오전 운동 선호", "scope": "global"})
    assert ai.status_code == 201 and ai.json()["active_for_judgment"] is False
    assert personal.active_memories(store) == []

    ok = client.post(
        "/api/memories",
        json={"content": "평일 저녁 7시 이후 운동", "scope": "global", "confirmed": True},
    ).json()
    assert ok["active_for_judgment"] is True and len(personal.active_memories(store)) == 1

    edited = fb.edit_memory(store, ok["memory_id"], "주말 오전 10시 운동")
    assert edited["content"] == "주말 오전 10시 운동"
    assert [m.content for m in personal.active_memories(store)] == ["주말 오전 10시 운동"]

    assert fb.delete_memory(store, ok["memory_id"]) is True
    assert personal.active_memories(store) == []
    assert all(m["memory_id"] != ok["memory_id"] for m in client.get("/api/memories").json())
    with pytest.raises(personal.PersonalError):
        fb.delete_memory(store, ok["memory_id"])


def test_personalization_pause_resume_and_isolation_between_users():
    store_a, store_b = InMemoryStore(), InMemoryStore()
    fb.record_feedback(store_a, recommendation_id="rec-1", pass_id="pass-a", action="rejected")
    fb.set_personalization(store_a, False)
    assert fb.personalization_active(store_a) is False
    # 다른 사용자(세션)에서는 보이지 않는다
    assert fb.personalization_active(store_b) is True
    assert fb.get_feedback_for(store_b, pass_id="pass-a", kind="deadline_action") == []
    kept, _ = fb.filter_recommendation(store_b, _rec(), as_of=date(2026, 12, 22))
    assert kept is not None
    # 복구
    back = fb.set_personalization(store_a, True)
    assert back["enabled"] is True
    assert [h["action"] for h in back["history"]] == ["pause", "resume"]
    # 같은 값 다시 보내면 기록을 더하지 않는다
    again = fb.set_personalization(store_a, True)
    assert len(again["history"]) == 2


def test_preference_change_impact_and_unconfirmed_preference_ignored(ctx):
    client, store = ctx
    # 확인하지 않은 선호는 현재 확인 사실에도, 목표로도 쓰지 않는다
    r = client.put(
        "/api/passes/pass-a/preference", json={"goal": "continue_using", "confirmed_at": None}
    )
    assert r.status_code == 200, r.text
    resolved = fb.resolve_preferences(store, store.get_pass("pass-a"))
    assert resolved["confirmed"] is False and resolved["source"] == "none"

    impact = fb.preference_change_impact(
        store, "pass-a", old_goal="continue_using", new_goal="want_to_end"
    )
    assert impact["changed"] is True and impact["applied_automatically"] is False
    parts = {a["part"] for a in impact["affected"]}
    assert {"recommendation", "alternatives_order"} <= parts
    assert any("환불" in a["detail"] for a in impact["affected"])

    same = fb.preference_change_impact(
        store, "pass-a", old_goal="want_to_end", new_goal="want_to_end"
    )
    assert same["changed"] is False and same["affected"] == []
    # 없는 이용권은 404
    with pytest.raises(fb.FeedbackError) as e:
        fb.preference_change_impact(store, "nope", old_goal="a", new_goal="b")
    assert e.value.status == 404
