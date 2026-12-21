"""Personal 프로필·이용권 선호(pass_pref)·기억(M1/M2) API (Wave 1 / 02a)."""

from app.api.deps import get_store
from app.main import app
from app.personal import service as personal
from app.schemas import Preference


def _store():
    return app.dependency_overrides[get_store]()


# ---------------- 프로필 ----------------
def test_profile_defaults_and_patch(client):
    r = client.get("/api/personal/profile")
    assert r.status_code == 200
    p = r.json()
    assert p["profile_version"] == 0 and p["display_name"] is None
    assert p["daily_notification_limit"] == 1
    assert p["quiet_hours"]["enabled"] is True
    assert p["quiet_hours"]["start"].startswith("21:00") and p["quiet_hours"]["end"].startswith(
        "09:00"
    )

    r = client.patch(
        "/api/personal/profile",
        json={
            "display_name": "  나경 ",
            "default_tone": "plain",
            "quiet_hours": {"enabled": True, "start": "22:00", "end": "08:00"},
            "daily_notification_limit": 2,
            "expected_version": 0,
        },
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["profile_version"] == 1
    assert p["display_name"] == "나경" and p["default_tone"] == "plain"
    assert p["quiet_hours"]["start"].startswith("22:00")
    assert p["daily_notification_limit"] == 2
    assert client.get("/api/personal/profile").json()["display_name"] == "나경"
    # 기존 이름 API와도 같은 값
    assert client.get("/api/profile").json()["display_name"] == "나경"


def test_profile_partial_patch_preserves_and_stale_409(client):
    client.patch("/api/personal/profile", json={"display_name": "나경", "expected_version": 0})
    r = client.patch(
        "/api/personal/profile", json={"quiet_hours": {"start": "23:00"}, "expected_version": 1}
    )
    assert r.status_code == 200
    p = r.json()
    assert p["display_name"] == "나경" and p["profile_version"] == 2
    assert p["quiet_hours"]["start"].startswith("23:00")
    assert p["quiet_hours"]["end"].startswith("09:00")
    stale = client.patch(
        "/api/personal/profile", json={"display_name": "다른", "expected_version": 1}
    )
    assert stale.status_code == 409 and stale.json()["error"] == "stale"
    assert stale.json()["current_version"] == 2
    assert stale.json()["latest"]["display_name"] == "나경"


def test_profile_invalid_values(client):
    for bad in ("", "   ", "가" * 21, "민\u200b지"):
        r = client.patch("/api/personal/profile", json={"display_name": bad})
        assert r.status_code == 422 and r.json()["error"] == "invalid_name"
    bad_limit = client.patch("/api/personal/profile", json={"daily_notification_limit": 11})
    assert bad_limit.status_code == 422 and bad_limit.json()["error"] == "invalid_daily_limit"
    same = client.patch(
        "/api/personal/profile", json={"quiet_hours": {"start": "09:00", "end": "09:00"}}
    )
    assert same.status_code == 422 and same.json()["error"] == "invalid_quiet_hours"


# ---------------- 이용권 선호 ----------------
def test_pass_preference_put_get_and_stored_as_preference(client):
    empty = client.get("/api/passes/pass-a/preference")
    assert empty.status_code == 200
    assert empty.json()["version"] == 0 and empty.json()["reminder_enabled"] is None

    r = client.put(
        "/api/passes/pass-a/preference",
        json={
            "reminder_enabled": True,
            "reminder_days": 3,
            "quiet_hours": {"enabled": True, "start": "21:00", "end": "09:00"},
            "tone": "plain",
            "goal": "continue_using",
        },
    )
    assert r.status_code == 200, r.text
    pref = r.json()
    assert pref["version"] == 1
    assert pref["reminder_enabled"] is True and pref["reminder_days"] == 3
    assert pref["quiet_hours"]["start"].startswith("21:00")
    assert pref["confirmed_at"] is not None
    assert client.get("/api/passes/pass-a/preference").json()["version"] == 1

    # PR #49가 읽는 그대로의 문서 (kind=pass_pref, doc_id=pass_id, Preference 검증 통과)
    hit = _store().get_doc("pass_pref", "pass-a")
    assert hit is not None
    stored = Preference.model_validate(hit[1])
    assert stored.ref.ref_id == "pass-a" and stored.ref.kind == "pass"
    assert stored.reminder_enabled is True and stored.reminder_days == 3
    assert stored.quiet_hours is not None and stored.quiet_hours.start.hour == 21
    # PersonalProfile.preferences에도 같은 선호가 반영된다
    profile = client.get("/api/personal/profile").json()
    assert any(
        p["ref"]["kind"] == "pass" and p["ref"]["ref_id"] == "pass-a"
        for p in profile["preferences"]
    )
    assert profile["profile_version"] >= 1


def test_pass_preference_shortcut_update_and_conflict(client):
    client.put("/api/passes/pass-a/preference", json={"reminder": "d3"})
    r = client.put("/api/passes/pass-a/preference", json={"reminder": "off"})
    assert r.status_code == 200 and r.json()["version"] == 2
    assert r.json()["reminder_enabled"] is False and r.json()["reminder_days"] is None
    stale = client.put(
        "/api/passes/pass-a/preference", json={"reminder": "d0", "expected_version": 1}
    )
    assert stale.status_code == 409 and stale.json()["error"] == "stale"
    assert stale.json()["current_version"] == 2


def test_pass_preference_invalid_and_unknown(client):
    assert client.get("/api/passes/nope/preference").status_code == 404
    assert client.put("/api/passes/nope/preference", json={"reminder": "d3"}).status_code == 404
    bad = client.put(
        "/api/passes/pass-a/preference", json={"reminder_enabled": True, "reminder_days": None}
    )
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_preference"
    bad2 = client.put("/api/passes/pass-a/preference", json={"reminder_days": 7})
    assert bad2.status_code == 422
    bad3 = client.put(
        "/api/passes/pass-a/preference",
        json={"quiet_hours": {"start": "09:00", "end": "09:00"}},
    )
    assert bad3.status_code == 422
    bad4 = client.put("/api/passes/pass-a/preference", json={"reminder": "d7"})
    assert bad4.status_code == 422 and bad4.json()["error"] == "invalid_preference"


# ---------------- 기억 (M1/M2) ----------------
def test_memory_unconfirmed_is_not_used_for_judgment(client):
    r = client.post(
        "/api/memories", json={"scope": "global", "kind": "tone", "content": "담백하게"}
    )
    assert r.status_code == 201, r.text
    mem = r.json()
    assert mem["tier"] == "M1" and mem["confirmed_at"] is None
    assert mem["active_for_judgment"] is False
    assert personal.active_memories(_store()) == []
    assert len(client.get("/api/memories").json()) == 1

    # 확인하면 판단에 반영된다
    conf = client.patch(f"/api/memories/{mem['memory_id']}", json={"confirmed": True})
    assert conf.status_code == 200 and conf.json()["confirmed_at"] is not None
    assert conf.json()["active_for_judgment"] is True
    assert [m.memory_id for m in personal.active_memories(_store())] == [mem["memory_id"]]
    assert [m["memory_id"] for m in client.get("/api/memories?confirmed=true").json()] == [
        mem["memory_id"]
    ]
    assert client.get("/api/memories?confirmed=false").json() == []


def test_pass_scoped_memory_and_filters(client):
    global_m = client.post(
        "/api/memories",
        json={"scope": "global", "content": "말투는 담백", "confirmed": True, "key": "tone"},
    ).json()
    pass_m = client.post(
        "/api/memories",
        json={
            "scope": "pass",
            "pass_id": "pass-a",
            "kind": "goal",
            "content": "계속 다니고 싶어요",
            "confirmed": True,
        },
    ).json()
    other_m = client.post(
        "/api/memories",
        json={
            "scope": "pass",
            "pass_id": "pass-b",
            "memory_type": "M2",
            "text": "환불하고 싶어요",
        },
    ).json()
    assert pass_m["tier"] == "M2" and other_m["tier"] == "M2"
    assert other_m["confirmed_at"] is None
    active_a = {m.memory_id for m in personal.active_memories(_store(), "pass-a")}
    assert active_a == {global_m["memory_id"], pass_m["memory_id"]}
    active_b = {m.memory_id for m in personal.active_memories(_store(), "pass-b")}
    assert active_b == {global_m["memory_id"]}  # unconfirmed M2 제외
    assert {m["memory_id"] for m in client.get("/api/memories?scope=pass").json()} == {
        pass_m["memory_id"],
        other_m["memory_id"],
    }
    assert {m["memory_id"] for m in client.get("/api/memories?pass_id=pass-b").json()} == {
        other_m["memory_id"]
    }
    assert {m["memory_id"] for m in client.get("/api/memories?tier=M1").json()} == {
        global_m["memory_id"]
    }
    assert {m["memory_id"] for m in client.get("/api/memories?kind=goal").json()} == {
        pass_m["memory_id"]
    }


def test_memory_patch_delete_immediate(client):
    m = client.post(
        "/api/memories", json={"scope": "global", "content": "처음 내용", "confirmed": True}
    ).json()
    r = client.patch(
        f"/api/memories/{m['memory_id']}", json={"content": "고친 내용", "confirmed": False}
    )
    assert r.status_code == 200
    assert r.json()["content"] == "고친 내용" and r.json()["confirmed_at"] is None
    assert personal.active_memories(_store()) == []

    d = client.delete(f"/api/memories/{m['memory_id']}")
    assert d.status_code == 204
    assert client.get("/api/memories").json() == []
    assert personal.active_memories(_store()) == []
    assert _store().get_doc("memory", m["memory_id"]) is None
    assert client.delete(f"/api/memories/{m['memory_id']}").status_code == 404
    assert client.patch(f"/api/memories/{m['memory_id']}", json={"content": "x"}).status_code == 404


def test_memory_validation(client):
    assert client.post("/api/memories", json={"scope": "global", "content": " "}).status_code == 422
    assert client.post("/api/memories", json={"scope": "pass", "content": "x"}).status_code == 422
    assert (
        client.post(
            "/api/memories", json={"scope": "global", "content": "x", "pass_id": "pass-a"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/memories", json={"scope": "pass", "pass_id": "nope", "content": "x"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/memories", json={"scope": "global", "content": "x", "tier": "M9"}
        ).status_code
        == 422
    )
    m = client.post(
        "/api/memories", json={"scope": "global", "content": "x", "confirmed": True}
    ).json()
    assert (
        client.patch(
            f"/api/memories/{m['memory_id']}", json={"scope": "global", "pass_id": "pass-a"}
        ).status_code
        == 422
    )


def test_memory_alias_fields(client):
    r = client.post(
        "/api/memories",
        json={"text": "카드 청구일은 25일", "key": "fact", "type": "M1", "scope": "global"},
    )
    assert r.status_code == 201
    m = r.json()
    assert m["content"] == "카드 청구일은 25일" and m["kind"] == "fact" and m["tier"] == "M1"
