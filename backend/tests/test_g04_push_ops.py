"""G04 웹 푸시·스케줄러 보완 + G05 운영 상태·환경 검증."""

import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore, now
from app.config import Settings, get_settings
from app.main import app
from app.notifications import catalog as cat
from app.notifications import push as push_mod
from app.notifications import store as nstore
from app.scheduler import tick
from tests.test_flow import user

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


class FakeTransport:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def send(self, subscription, payload, vapid):
        self.calls.append(subscription["endpoint"])
        return dict(self.results[min(len(self.calls), len(self.results)) - 1])


def _item(nid="ntf-g04-1"):
    return {
        "notification_id": nid,
        "code": "N36",
        "kind": "action",
        "title": cat.title_for("N36"),
        "body": "내용",
        "target": {"type": "pass", "pass_id": "pass-a"},
        "created_at": now().isoformat(),
        "read": False,
    }


def _store():
    return app.dependency_overrides[get_store]()


def test_expired_subscription_is_pruned_on_status_list_and_send(client):
    past_ms = (DAY.timestamp() - 3600) * 1000
    future_ms = (DAY.timestamp() + 86400 * 30) * 1000
    r1 = client.post("/api/push/subscriptions", json={**SUB, "expiration_time": past_ms})
    assert r1.status_code == 201, r1.text
    other = {**SUB, "endpoint": "https://updates.push.services.mozilla.com/wpush/v2/keep"}
    r2 = client.post("/api/push/subscriptions", json={**other, "expiration_time": future_ms})
    assert r2.status_code == 201

    status = client.get("/api/push/status").json()
    assert status["configured"] is False  # 테스트 기본 VAPID 없음
    assert status["subscription_count"] == 1 and status["expired_pruned"] == 1
    assert status["service_worker"] == "/sw.js"
    items = client.get("/api/push/subscriptions").json()
    assert (
        items["count"] == 1 and items["items"][0]["subscription_id"] == r2.json()["subscription_id"]
    )

    # 발송 때도 만료 구독은 정리하고 남은 구독에만 보낸다
    r3 = client.post("/api/push/subscriptions", json={**SUB, "expiration_time": past_ms})
    assert r3.status_code in (200, 201)
    fake = FakeTransport([{"ok": True, "status_code": 201, "error": None}])
    out = push_mod.send_notification(
        _store(), _item(), settings=VAPID_SETTINGS, transport=fake, at=DAY
    )
    assert out["sent"] == 1 and out["failed"] == 0 and out["pruned_expired"] == 1
    assert all("fcm.googleapis.com" not in e for e in fake.calls)  # 만료 기기에는 안 보냄


def test_transient_push_failure_is_retried_once_and_recorded(client):
    assert client.post("/api/push/subscriptions", json=SUB).status_code == 201
    fake = FakeTransport(
        [
            {"ok": False, "status_code": 503, "error": "ServiceUnavailable"},
            {"ok": True, "status_code": 201, "error": None},
        ]
    )
    out = push_mod.send_notification(
        _store(), _item(), settings=VAPID_SETTINGS, transport=fake, at=DAY
    )
    assert (out["sent"], out["failed"], out["fallback"]) == (1, 0, None)
    assert out["results"][0]["attempts"] == 2 and len(fake.calls) == 2
    logs = _store().list_docs(nstore.PUSH_LOG)
    assert logs[0][2]["sent"] == 1 and logs[0][2]["results"][0]["attempts"] == 2

    # 실패가 계속되면 2번 시도 뒤 실패로 기록하고 인앱 폴백
    fake2 = FakeTransport([{"ok": False, "status_code": 500, "error": "boom"}])
    out2 = push_mod.send_notification(
        _store(), _item("ntf-g04-2"), settings=VAPID_SETTINGS, transport=fake2, at=DAY
    )
    assert out2["sent"] == 0 and out2["failed"] == 1 and out2["fallback"] == "in_app"
    assert out2["results"][0]["attempts"] == 2


# ---------------- 스케줄러 ----------------


def test_tick_cleans_expired_push_subscriptions_and_records_state(client):
    store = _store()
    store.save_pass(user("pass-a"))
    past_ms = (time.time() - 60) * 1000
    assert (
        client.post("/api/push/subscriptions", json={**SUB, "expiration_time": past_ms}).status_code
        == 201
    )
    rep = tick.tick_store(store, as_of=DAY)
    assert rep["push_subscriptions_expired"] == 1
    assert nstore.list_push_subscriptions(store) == []
    state = store.get_doc("scheduler_state", "last_tick")
    assert state is not None and state[1]["as_of"] == DAY.isoformat()


def test_tick_recovers_missing_notification_after_restart():
    """이벤트 장부는 남고 알림 저장만 빠진 상태(=재시작·장애)에서 다시 돌리면 복구되고 중복은 0."""
    store = InMemoryStore()
    store.save_pass(user("pass-a", contract__expires_on=DAY.date()))
    first = tick.tick_store(store, as_of=DAY)
    assert first["notifications_new"] >= 1
    ids = [d for d, _v, _b in store.list_docs(nstore.NOTIFICATION)]
    assert ids
    # 알림 하나가 사라진 상황
    store.delete_doc(nstore.NOTIFICATION, ids[0])
    second = tick.tick_store(store, as_of=DAY)
    assert second["notifications_new"] == 1
    assert len(store.list_docs(nstore.NOTIFICATION)) == len(ids)
    # 같은 상태에서 한 번 더 → 중복 없음
    third = tick.tick_store(store, as_of=DAY)
    assert third["notifications_new"] == 0


# ---------------- G05 운영 상태·환경 검증 ----------------


def test_ready_endpoint_reports_checks_without_secrets(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-fake-ready-secret-000")
    body = TestClient(app).get("/health/ready")
    assert body.status_code == 200
    j = body.json()
    assert j["status"] == "ok"
    checks = j["checks"]
    assert checks["database"]["kind"] in ("memory", "postgres")
    assert "enabled" in checks["scheduler"] and "runner_installed" in checks["scheduler"]
    assert "google_mode" in checks["connectors"]
    assert set(checks["public_data"]) == {"connected", "connection_pending"}
    assert checks["config"]["session_cookie_secure"] is False
    assert "fake-ready-secret" not in body.text


def _prod(**over):
    base = dict(
        _env_file=None,
        production_mode=True,
        database_url="postgresql://fake.invalid/db",
        session_cookie_secure=True,
        auth_provider="google",
        app_base_url="https://api.example.org",
        google_oauth_client_id="test-client",
        google_oauth_client_secret="s" * 32,
        connector_token_key="k" * 32,
    )
    base.update(over)
    return Settings(**base)


def test_production_config_validates_scheduler_push_redirect_and_public_urls():
    _prod().validate_deployment()  # 기본은 통과
    bad_cases = [
        {"scheduler_enabled": True, "internal_tick_token": ""},
        {"scheduler_enabled": True, "internal_tick_token": "short"},
        {"vapid_public_key": "only-public"},
        {"vapid_private_key": "only-private"},
        {
            "vapid_public_key": "pub",
            "vapid_private_key": "priv",
            "vapid_subject": "admin@example.com",
        },
        {"auth_success_redirect": "http://app.example.org/"},
        {"connector_success_redirect": "https://user:pass@app.example.org/"},
        {"consumer_agency_api_url": "http://api.odcloud.kr/api/x"},
        {"kakao_local_search_url": "http://dapi.kakao.com/v2/local/search/keyword.json"},
    ]
    for over in bad_cases:
        with pytest.raises(RuntimeError):
            _prod(**over).validate_deployment()
    ok = _prod(
        scheduler_enabled=True,
        internal_tick_token="t" * 24,
        vapid_public_key="pub",
        vapid_private_key="priv",
        vapid_subject="mailto:ops@example.org",
        auth_success_redirect="https://app.example.org/",
        connector_success_redirect="https://app.example.org/settings",
        consumer_agency_api_url="https://api.odcloud.kr/api/150/v1/uddi:x",
        kakao_local_search_url="https://dapi.kakao.com/v2/local/search/keyword.json",
    )
    ok.validate_deployment()
