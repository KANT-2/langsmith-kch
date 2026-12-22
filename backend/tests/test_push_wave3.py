"""Web Push 구독 API · VAPID · transport 모킹 · 실패/키 미설정 인앱 폴백 (Wave 3 / 09)."""

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.api.deps import get_store
from app.approval.store import now
from app.main import app
from app.notifications import catalog as cat
from app.notifications import push as push_mod
from app.notifications import store as nstore

KST = ZoneInfo("Asia/Seoul")
DAY = datetime(2026, 12, 21, 10, 0, tzinfo=KST)
SUB = {
    "endpoint": "https://fcm.googleapis.com/fcm/send/abc123",
    "keys": {
        "p256dh": "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LF",
        "auth": "tBHItJI5svbpez7KI4CCXg",
    },
}
VAPID_SETTINGS = SimpleNamespace(
    vapid_public_key="BLoTestPublicKey",
    vapid_private_key="-----BEGIN PRIVATE KEY-----\ntest\n-----END PRIVATE KEY-----",
    vapid_subject="mailto:test@example.com",
)
NoVapidSettings = SimpleNamespace(
    vapid_public_key="", vapid_private_key="", vapid_subject="mailto:test@example.com"
)


class FakeTransport:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or {"ok": True, "status_code": 201, "error": None}

    def send(self, subscription, payload, vapid):
        self.calls.append((subscription, payload, vapid))
        return dict(self.result)


def _store():
    return app.dependency_overrides[get_store]()


def _item(code="N36", nid="ntf-push-1", target=None):
    return {
        "notification_id": nid,
        "code": code,
        "kind": "action",
        "title": cat.title_for(code),
        "body": cat.body_for(code, name="친구 B", biz="A필라테스", n=3, detail="내용"),
        "target": target or {"type": "pass", "pass_id": "pass-a"},
        "created_at": now().isoformat(),
        "read": False,
    }


def _put(code="N36", nid="ntf-push-1", target=None):
    rec = nstore.NotificationRecord(
        notification_id=nid,
        code=code,
        kind="action",
        title=cat.title_for(code),
        body=cat.body_for(code, name="친구 B", biz="A필라테스", n=3, detail="내용"),
        target=target or {"type": "pass", "pass_id": "pass-a"},
        created_at=now(),
    )
    assert nstore.put_notification(_store(), rec) is True
    return nid


def test_vapid_public_key_reports_configured_or_not(client, monkeypatch):
    monkeypatch.setitem(app.state._state, "settings", NoVapidSettings)
    out = client.get("/api/push/vapid-public-key").json()
    assert out["configured"] is False and out["public_key"] == ""
    monkeypatch.setitem(app.state._state, "settings", VAPID_SETTINGS)
    out2 = client.get("/api/push/vapid-public-key").json()
    assert out2["configured"] is True and out2["public_key"] == "BLoTestPublicKey"


def test_push_subscription_crud_and_validation(client):
    r = client.post("/api/push/subscriptions", json=SUB)
    assert r.status_code == 201, r.text
    sub = r.json()
    assert sub["subscription_id"].startswith("sub-")
    assert sub["endpoint"] == SUB["endpoint"] and sub["keys"]["auth"] == SUB["keys"]["auth"]
    # 같은 endpoint 다시 등록 → 같은 id, 200 갱신
    again = client.post("/api/push/subscriptions", json={**SUB, "user_agent": "iPhone Safari"})
    assert again.status_code == 200 and again.json()["subscription_id"] == sub["subscription_id"]
    assert again.json()["user_agent"] == "iPhone Safari"
    assert len(client.get("/api/push/subscriptions").json()["items"]) == 1
    # 다른 기기 구독 추가
    other = {**SUB, "endpoint": "https://updates.push.services.mozilla.com/wpush/v2/xyz"}
    r2 = client.post("/api/push/subscriptions", json=other)
    assert r2.status_code == 201 and r2.json()["subscription_id"] != sub["subscription_id"]
    assert len(client.get("/api/push/subscriptions").json()["items"]) == 2
    # 삭제
    d = client.delete(f"/api/push/subscriptions/{sub['subscription_id']}")
    assert d.status_code == 200 and d.json()["deleted"] is True
    assert client.delete(f"/api/push/subscriptions/{sub['subscription_id']}").status_code == 404
    assert len(client.get("/api/push/subscriptions").json()["items"]) == 1
    # 검증: http endpoint·짧은 키·모르는 필드
    assert (
        client.post(
            "/api/push/subscriptions", json={**SUB, "endpoint": "http://x.test/a"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/push/subscriptions", json={**SUB, "keys": {"p256dh": "short", "auth": "x"}}
        ).status_code
        == 422
    )
    assert client.post("/api/push/subscriptions", json={**SUB, "typo": 1}).status_code == 422


def test_send_notification_uses_transport_and_sends_payload(client):
    assert client.post("/api/push/subscriptions", json=SUB).status_code == 201
    fake = FakeTransport()
    out = push_mod.send_notification(
        _store(), _item("N36"), settings=VAPID_SETTINGS, transport=fake, at=DAY
    )
    assert (out["sent"], out["failed"], out["fallback"], out["reason"]) == (1, 0, None, None)
    assert len(fake.calls) == 1
    sub, payload, vapid = fake.calls[0]
    assert sub["endpoint"] == SUB["endpoint"]
    assert vapid.public_key == "BLoTestPublicKey" and vapid.subject == "mailto:test@example.com"
    assert payload["notification_id"] == "ntf-push-1" and payload["code"] == "N36"
    assert payload["title"] == "입금은 쉽고, 입 떼기는 어렵고."
    assert payload["target"] == {"type": "pass", "pass_id": "pass-a"}
    # 발송 기록이 push_log에 남는다
    logs = _store().list_docs(nstore.PUSH_LOG)
    assert len(logs) == 1 and logs[0][2]["sent"] == 1 and logs[0][2]["code"] == "N36"


def test_send_notification_falls_back_to_in_app_without_subscription_or_vapid(client):
    fake = FakeTransport()
    # 구독 없음
    out = push_mod.send_notification(
        _store(), _item(), settings=VAPID_SETTINGS, transport=fake, at=DAY
    )
    assert out["sent"] == 0 and out["fallback"] == "in_app"
    assert out["reason"] == "no_subscription" and fake.calls == []
    # 구독은 있지만 VAPID 키 없음 → transport를 부르지 않는다
    assert client.post("/api/push/subscriptions", json=SUB).status_code == 201
    out2 = push_mod.send_notification(
        _store(), _item(), settings=NoVapidSettings, transport=fake, at=DAY
    )
    assert out2["sent"] == 0 and out2["fallback"] == "in_app"
    assert out2["reason"] == "vapid_unconfigured" and fake.calls == []


def test_send_notification_failure_falls_back_and_prunes_gone_subscription(client):
    a = client.post("/api/push/subscriptions", json=SUB).json()
    other = {**SUB, "endpoint": "https://updates.push.services.mozilla.com/wpush/v2/xyz"}
    b = client.post("/api/push/subscriptions", json=other).json()
    store = _store()
    # 500 실패 → 인앱 폴백, 구독은 남는다
    fake = FakeTransport({"ok": False, "status_code": 500, "error": "WebPushException"})
    fail = push_mod.send_notification(
        store, _item(), settings=VAPID_SETTINGS, transport=fake, at=DAY
    )
    assert fail["sent"] == 0 and fail["failed"] == 2
    assert fail["fallback"] == "in_app" and fail["reason"] == "all_failed"
    assert len(store.list_docs(nstore.PUSH_SUBSCRIPTION)) == 2
    # 410 Gone → 그 구독을 지운다
    gone = FakeTransport({"ok": False, "status_code": 410, "error": "WebPushException"})
    out = push_mod.send_notification(
        store, _item(), settings=VAPID_SETTINGS, transport=gone, at=DAY
    )
    assert out["fallback"] == "in_app"
    assert len(store.list_docs(nstore.PUSH_SUBSCRIPTION)) == 0
    assert not nstore.get_push_subscription(store, a["subscription_id"])
    assert not nstore.get_push_subscription(store, b["subscription_id"])


def test_push_capable_uses_catalog_channel():
    assert push_mod.push_capable("N36") is True
    assert push_mod.push_capable("N28") is True  # 조건부
    assert push_mod.push_capable("N01") is False  # 인앱 전용
    assert push_mod.push_capable("UNKNOWN") is False


def test_dispatch_sends_push_for_delivered_push_channel_and_falls_back_on_failure(
    client, monkeypatch
):
    monkeypatch.setitem(app.state._state, "settings", VAPID_SETTINGS)
    fake = FakeTransport()
    monkeypatch.setitem(app.state._state, "push_transport", fake)
    assert client.post("/api/push/subscriptions", json=SUB).status_code == 201
    _put("N36", nid="ntf-p36")
    out = client.post(
        "/api/notifications/dispatch",
        json={"at": DAY.isoformat(), "push": True},
    ).json()
    assert [d["notification_id"] for d in out["delivered"]] == ["ntf-p36"]
    assert len(out["push"]) == 1
    assert (out["push"][0]["sent"], out["push"][0]["fallback"]) == (1, None)
    assert len(fake.calls) == 1 and fake.calls[0][1]["code"] == "N36"
    # 인앱 알림함에도 그대로 남는다
    codes = [i["code"] for i in client.get("/api/notifications").json()["items"]]
    assert "N36" in codes

    # 발송 실패 transport → response에 인앱 폴백 표시, 알림함은 그대로
    store = _store()
    with store.lock:
        for doc_id, _v, _b in list(store.list_docs(nstore.DELIVERY)):
            store.delete_doc(nstore.DELIVERY, doc_id)
    monkeypatch.setitem(
        app.state._state,
        "push_transport",
        FakeTransport({"ok": False, "status_code": 503, "error": "ServiceUnavailable"}),
    )
    out2 = client.post(
        "/api/notifications/dispatch",
        json={"at": datetime(2026, 12, 22, 10, 0, tzinfo=KST).isoformat(), "push": True},
    ).json()
    assert out2["delivered"][0]["notification_id"] == "ntf-p36"
    assert out2["push"][0]["fallback"] == "in_app" and out2["push"][0]["failed"] == 1
    codes2 = [i["code"] for i in client.get("/api/notifications").json()["items"]]
    assert "N36" in codes2
