"""Web Push 구독 주소 SSRF 방지 (상용 출시 차단 사유: 푸시 주소 보안)."""

import pytest

from app.approval.store import InMemoryStore
from app.notifications import push as push_mod
from app.notifications import store as nstore
from app.notifications.endpoint_policy import PushEndpointRejected, check_push_endpoint

KEYS = {"p256dh": "B" * 87, "auth": "a" * 22}

OK = [
    "https://fcm.googleapis.com/fcm/send/abc",
    "https://updates.push.services.mozilla.com/wpush/v2/x",
    "https://web.push.apple.com/QH",
    "https://db5p.notify.windows.com/w/?token=1",
    "https://FCM.googleapis.com./fcm/send/abc",
]
BAD = [
    ("http://fcm.googleapis.com/x", "scheme"),
    ("https://169.254.169.254/latest/meta-data", "ip_literal"),
    ("https://127.0.0.1/x", "ip_literal"),
    ("https://[::1]/x", "ip_literal"),
    ("https://localhost/x", "host_not_allowed"),
    ("https://internal.svc.cluster.local/x", "host_not_allowed"),
    ("https://fcm.googleapis.com.evil.example/x", "host_not_allowed"),
    ("https://evilfcm.googleapis.com.attacker.io/x", "host_not_allowed"),
    ("https://user:pw@fcm.googleapis.com/x", "userinfo"),
    ("https://fcm.googleapis.com:8443/x", "port"),
    ("https://fcm.googleapis.com:99999/x", "malformed"),
]


@pytest.mark.parametrize("url", OK)
def test_known_push_services_allowed(url):
    assert check_push_endpoint(url) == url


@pytest.mark.parametrize("url,code", BAD)
def test_internal_or_foreign_endpoints_rejected(url, code):
    with pytest.raises(PushEndpointRejected) as e:
        check_push_endpoint(url)
    assert str(e.value) == code


@pytest.mark.parametrize("url,_", BAD)
def test_api_refuses_registration(client, url, _):
    r = client.post("/api/push/subscriptions", json={"endpoint": url, "keys": KEYS})
    assert r.status_code == 422
    listed = client.get("/api/push/subscriptions").json()
    rows = listed.get("subscriptions", []) if isinstance(listed, dict) else listed
    assert not any(row.get("endpoint") == url for row in rows)


def test_stored_legacy_internal_subscription_is_never_contacted(monkeypatch):
    """정책 이전에 저장된 내부 주소 구독도 발송 단계에서 막힌다."""
    calls = []

    class Recorder:
        def send(self, subscription, payload, vapid):
            calls.append(subscription["endpoint"])
            return {"ok": True, "status_code": 201, "error": None}

    subs = [
        {"subscription_id": "s1", "endpoint": "https://169.254.169.254/x", "keys": KEYS},
        {
            "subscription_id": "s2",
            "endpoint": "https://fcm.googleapis.com/fcm/send/ok",
            "keys": KEYS,
        },
    ]
    monkeypatch.setattr(nstore, "list_push_subscriptions", lambda store: subs)
    monkeypatch.setattr(
        push_mod,
        "vapid_config",
        lambda settings=None: push_mod.VapidConfig("pub", "priv", "mailto:x@y"),
    )
    out = push_mod.send_notification(
        InMemoryStore(), {"notification_id": "n1", "code": "X"}, transport=Recorder()
    )
    assert calls == ["https://fcm.googleapis.com/fcm/send/ok"]
    errors = {r["subscription_id"]: r["error"] for r in out["results"]}
    assert errors["s1"] == "endpoint_rejected:ip_literal"
