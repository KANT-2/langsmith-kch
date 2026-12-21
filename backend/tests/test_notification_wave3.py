"""알림 유예/스누즈 영속 큐 · dispatch(Wave 1 프로필/선호 우선) · 최소 간격 (Wave 3 / 09)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.approval.store import now
from app.main import app
from app.notifications import catalog as cat
from app.notifications import store as nstore

KST = ZoneInfo("Asia/Seoul")
DAY = datetime(2026, 12, 21, 10, 0, tzinfo=KST)
NIGHT = datetime(2026, 12, 21, 22, 40, tzinfo=KST)
MORNING = datetime(2026, 12, 22, 9, 0, tzinfo=KST)


def _store():
    from app.api.deps import get_store

    return app.dependency_overrides[get_store]()


def _put(code="N01", nid=None, target=None, at=None, kind="info"):
    store = _store()
    nid = nid or f"ntf-test-{code}"
    target = target if target is not None else {"type": "pass", "pass_id": "pass-a"}
    rec = nstore.NotificationRecord(
        notification_id=nid,
        code=code,
        kind=kind,
        title=cat.title_for(code),
        body=cat.body_for(code, biz="A필라테스", n=3, detail="내용"),
        target=target,
        created_at=at or now(),
    )
    assert nstore.put_notification(store, rec) is True
    return nid


def _inbox(client, at=None):
    params = {"at": at.isoformat()} if at else None
    r = client.get("/api/notifications", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _codes(items):
    return sorted(i["code"] for i in items)


# ── 스누즈/유예 영속 큐 ─────────────────────────────────────────


def test_user_snooze_hides_until_defer_until_and_suppresses_duplicates(client):
    nid = _put("N01")
    r = client.post(
        f"/api/notifications/{nid}/snooze",
        json={"reason": "user_snooze", "days": 7, "at": DAY.isoformat()},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["reason"] == "user_snooze" and out["queued"] is True
    assert out["duplicate"] is False
    assert out["defer_until"] == "2026-12-28T10:00:00+09:00"
    assert out["code"] == "N01" and out["title"] == "첫 약속, 접수했습니다."

    # defer_until 전에는 알림함에서 숨고, 지나면 다시 보인다
    assert _inbox(client, at=datetime(2026, 12, 28, 9, 59, tzinfo=KST))["items"] == []
    shown = _inbox(client, at=datetime(2026, 12, 28, 10, 0, tzinfo=KST))
    assert [i["notification_id"] for i in shown["items"]] == [nid]
    assert shown["unread"] == 1

    # 같은 요청을 다시 보내면 한 줄 유지 + duplicate=true
    again = client.post(
        f"/api/notifications/{nid}/snooze",
        json={"reason": "user_snooze", "days": 7, "at": DAY.isoformat()},
    )
    assert again.json()["duplicate"] is True
    assert len(_store().list_docs(nstore.DEFER)) == 1
    # 7일 안에 다시 미뤄도 더 짧게 당기지 않는다 (마지막 종료 시각 유지)
    shorter = client.post(
        f"/api/notifications/{nid}/snooze",
        json={
            "reason": "user_snooze",
            "days": 3,
            "at": datetime(2026, 12, 22, 10, 0, tzinfo=KST).isoformat(),
        },
    )
    assert shorter.status_code == 200
    assert shorter.json()["defer_until"] == "2026-12-28T10:00:00+09:00"

    # 큐 조회: active에 남아 있고, 지난 뒤에는 due로 내려온다
    q = client.get("/api/notifications/queue", params={"at": DAY.isoformat()}).json()
    assert [e["notification_id"] for e in q["active"]] == [nid]
    q_later = client.get(
        "/api/notifications/queue",
        params={"at": datetime(2026, 12, 28, 10, 0, tzinfo=KST).isoformat()},
    ).json()
    assert q_later["active"] == [] and len(q_later["due"]) == 1

    # 취소하면 바로 다시 보인다
    cleared = client.delete(f"/api/notifications/{nid}/snooze")
    assert cleared.json()["cleared"] is True
    assert [i["notification_id"] for i in _inbox(client)["items"]] == [nid]


def test_snooze_reasons_quiet_hours_and_daily_limit_use_profile_quiet_hours(client):
    # 프로필 조용한 시간 21–09
    client.patch(
        "/api/personal/profile",
        json={"quiet_hours": {"enabled": True, "start": "21:00", "end": "09:00"}},
    )
    n1 = _put("N01", nid="ntf-q1")
    n2 = _put("N02", nid="ntf-q2")
    r1 = client.post(
        f"/api/notifications/{n1}/snooze",
        json={"reason": "quiet_hours", "at": NIGHT.isoformat()},
    )
    assert r1.json()["defer_until"] == "2026-12-22T09:00:00+09:00"
    r2 = client.post(
        f"/api/notifications/{n2}/snooze",
        json={"reason": "daily_limit", "at": NIGHT.isoformat()},
    )
    assert r2.json()["defer_until"] == "2026-12-22T09:00:00+09:00"

    # quiet_hours 사유를 낮에 걸면 다음 조용한 시간 시작(21:00)으로 미룬다
    r3 = client.post(
        f"/api/notifications/{n1}/snooze",
        json={"reason": "quiet_hours", "at": DAY.isoformat()},
    )
    assert r3.json()["defer_until"] == "2026-12-21T21:00:00+09:00"

    # pass_pref.quiet_hours가 PersonalProfile을 덮어쓴다 (23:00–07:00)
    client.put(
        "/api/passes/pass-a/preference",
        json={"quiet_hours": {"enabled": True, "start": "23:00", "end": "07:00"}},
    )
    r4 = client.post(
        f"/api/notifications/{n1}/snooze",
        json={"reason": "quiet_hours", "at": NIGHT.isoformat()},
    )
    assert r4.json()["defer_until"] == "2026-12-21T23:00:00+09:00"


def test_snooze_validation_and_unknown(client):
    nid = _put("N01")
    assert (
        client.post(
            "/api/notifications/ntf-none/snooze", json={"reason": "user_snooze"}
        ).status_code
        == 404
    )
    bad_until = client.post(
        f"/api/notifications/{nid}/snooze",
        json={"until": "2020-01-01T00:00:00+09:00", "at": DAY.isoformat()},
    )
    assert bad_until.status_code == 422 and bad_until.json()["error"] == "invalid_until"
    bad_reason = client.post(f"/api/notifications/{nid}/snooze", json={"reason": "nope"})
    assert bad_reason.status_code == 422
    naive = client.post(f"/api/notifications/{nid}/snooze", json={"at": "2026-12-21T10:00:00"})
    assert naive.status_code == 422  # 시간대 없는 시각


# ── dispatch: 조용한 시간 · 일일 한도 · 위험 예외 · 프로필 우선 ──


def test_dispatch_holds_general_in_quiet_hours_and_delivers_at_morning(client):
    _put("N01", nid="ntf-a1")
    night = client.post(
        "/api/notifications/dispatch", json={"at": NIGHT.isoformat(), "push": False}
    ).json()
    assert night["delivered"] == []
    [held] = night["held"]
    assert (held["reason"], held["code"]) == ("quiet_hours", "N01")
    assert held["defer_until"] == "2026-12-22T09:00:00+09:00"
    # 큐에 영속 저장
    assert [e["notification_id"] for e in night["queue"]] == ["ntf-a1"]
    assert night["queue"][0]["reason"] == "quiet_hours"

    morning = client.post(
        "/api/notifications/dispatch", json={"at": MORNING.isoformat(), "push": False}
    ).json()
    assert [(d["notification_id"], d["reason"]) for d in morning["delivered"]] == [("ntf-a1", "ok")]
    assert morning["held"] == [] and morning["queue"] == []
    # 같은 날 다시 보내지 않는다
    again = client.post(
        "/api/notifications/dispatch", json={"at": MORNING.isoformat(), "push": False}
    ).json()
    assert again["delivered"] == []
    assert again["held"][0]["reason"] == "already_sent"


def test_dispatch_risk_notification_bypasses_quiet_hours_and_daily_limit(client):
    _put("N20", nid="ntf-risk", kind="action")
    out = client.post(
        "/api/notifications/dispatch", json={"at": NIGHT.isoformat(), "push": False}
    ).json()
    assert [(d["notification_id"], d["classification"], d["reason"]) for d in out["delivered"]] == [
        ("ntf-risk", "risk", "risk_exempt")
    ]


def test_dispatch_daily_limit_from_personal_profile_and_moves_to_next_briefing(client):
    client.patch(
        "/api/personal/profile",
        json={"quiet_hours": {"enabled": True, "start": "21:00", "end": "09:00"}},
    )
    base = now()
    _put("N02", nid="ntf-g2", at=base - timedelta(minutes=1))
    _put("N01", nid="ntf-g1", at=base)
    out = client.post(
        "/api/notifications/dispatch", json={"at": DAY.isoformat(), "push": False}
    ).json()
    assert [d["notification_id"] for d in out["delivered"]] == ["ntf-g1"]
    assert [(h["notification_id"], h["reason"]) for h in out["held"]] == [("ntf-g2", "daily_limit")]
    assert out["held"][0]["defer_until"] == "2026-12-22T09:00:00+09:00"
    assert out["daily_notification_limit"] == 1 and out["sent_general_today"] == 0
    assert out["queue"][0]["reason"] == "daily_limit"

    # 프로필 한도를 2로 올리면 같은 날 두 건 모두 보낸다
    store = _store()
    with store.lock:
        for doc_id, _version, _body in list(store.list_docs(nstore.DELIVERY)):
            store.delete_doc(nstore.DELIVERY, doc_id)
        store.delete_doc(nstore.DEFER, "ntf-g2")
    client.patch(
        "/api/personal/profile",
        json={"daily_notification_limit": 2, "expected_version": 1},
    )
    out2 = client.post(
        "/api/notifications/dispatch", json={"at": DAY.isoformat(), "push": False}
    ).json()
    assert sorted(d["notification_id"] for d in out2["delivered"]) == ["ntf-g1", "ntf-g2"]
    assert out2["daily_notification_limit"] == 2


def test_personal_profile_takes_precedence_over_legacy_settings(client):
    # 기존 저장 데이터 충돌을 재현한다. PUT은 명시적 사용자 변경이므로 사용하지 않는다.
    r = client.patch(
        "/api/personal/profile",
        json={
            "quiet_hours": {"enabled": True, "start": "21:00", "end": "09:00"},
            "daily_notification_limit": 1,
        },
    )
    assert r.status_code == 200
    store = _store()
    with store.lock:
        store.put_doc(
            nstore.SETTINGS,
            "me",
            {
                "quiet_hours": {"enabled": False, "start": "21:00", "end": "09:00"},
                "daily_notification_limit": 5,
            },
        )
    got = client.get("/api/notifications/settings").json()
    assert got["quiet_hours"]["enabled"] is True and got["daily_notification_limit"] == 1
    _put("N01", nid="ntf-p1")
    out = client.post(
        "/api/notifications/dispatch", json={"at": NIGHT.isoformat(), "push": False}
    ).json()
    assert out["delivered"] == [] and out["held"][0]["reason"] == "quiet_hours"
    assert out["daily_notification_limit"] == 1


def test_explicit_notification_settings_update_personal_profile(client):
    r = client.patch(
        "/api/personal/profile",
        json={"daily_notification_limit": 1},
    )
    assert r.status_code == 200
    r = client.put(
        "/api/notifications/settings",
        json={
            "quiet_hours": {"enabled": False, "start": "21:00", "end": "09:00"},
            "daily_notification_limit": 5,
        },
    )
    assert r.status_code == 200
    profile = client.get("/api/personal/profile").json()
    assert profile["daily_notification_limit"] == 5
    assert profile["quiet_hours"]["enabled"] is False
    got = client.get("/api/notifications/settings").json()
    assert got["daily_notification_limit"] == 5
    _put("N01", nid="ntf-explicit")
    out = client.post(
        "/api/notifications/dispatch", json={"at": NIGHT.isoformat(), "push": False}
    ).json()
    assert out["daily_notification_limit"] == 5
    assert [d["notification_id"] for d in out["delivered"]] == ["ntf-explicit"]


def test_pass_pref_quiet_hours_overrides_personal_profile_but_limit_comes_from_profile(client):
    client.patch(
        "/api/personal/profile",
        json={
            "quiet_hours": {"enabled": True, "start": "21:00", "end": "09:00"},
            "daily_notification_limit": 1,
        },
    )
    client.put("/api/passes/pass-a/preference", json={"quiet_hours": {"enabled": False}})
    _put("N01", nid="ntf-pref", target={"type": "pass", "pass_id": "pass-a"})
    out = client.post(
        "/api/notifications/dispatch", json={"at": NIGHT.isoformat(), "push": False}
    ).json()
    assert [d["notification_id"] for d in out["delivered"]] == ["ntf-pref"]
    assert out["overrides"]["ntf-pref"]["source"] == "pass_pref"
    assert out["overrides"]["ntf-pref"]["quiet_hours"]["enabled"] is False


def test_dispatch_min_interval_suppresses_same_code_and_target_within_7_days(client):
    _put("N09", nid="ntf-int-1", target={"type": "pass", "pass_id": "pass-a"})
    first = client.post(
        "/api/notifications/dispatch", json={"at": DAY.isoformat(), "push": False}
    ).json()
    assert [d["notification_id"] for d in first["delivered"]] == ["ntf-int-1"]
    # 다음 날 같은 코드·같은 대상 알림이 새로 생겨도 7일 간격이 안 차면 보내지 않는다
    _put(
        "N09",
        nid="ntf-int-2",
        target={"type": "pass", "pass_id": "pass-a"},
        at=datetime(2026, 12, 22, 9, 0, tzinfo=KST),
    )
    next_day = client.post(
        "/api/notifications/dispatch",
        json={"at": datetime(2026, 12, 22, 10, 0, tzinfo=KST).isoformat(), "push": False},
    ).json()
    assert next_day["delivered"] == []
    assert {h["notification_id"]: h["reason"] for h in next_day["held"]} == {
        "ntf-int-1": "min_interval",
        "ntf-int-2": "min_interval",
    }
    assert next_day["held"][0]["defer_until"] == "2026-12-28T10:00:00+09:00"


def test_dispatch_respects_user_snooze_queue(client):
    nid = _put("N01")
    client.post(
        f"/api/notifications/{nid}/snooze",
        json={"reason": "user_snooze", "days": 7, "at": DAY.isoformat()},
    )
    out = client.post(
        "/api/notifications/dispatch", json={"at": DAY.isoformat(), "push": False}
    ).json()
    assert out["delivered"] == []
    assert out["held"][0]["reason"] == "user_snooze"
    assert out["held"][0]["defer_until"] == "2026-12-28T10:00:00+09:00"
