"""G01 Google 연동 보완: 권한 철회(revoke) · 재인증 표시 · redirect URI 검증 · 실패 복구."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import get_settings
from app.connectors import tokens
from app.connectors.google import (
    GOOGLE_REVOKE_URL,
    GoogleWorkspaceProvider,
    StubWorkspaceProvider,
    WorkspaceError,
    validate_redirect_uri,
)
from app.main import app


def connect(c):
    r = c.get("/api/connectors/google/connect", follow_redirects=False)
    assert r.status_code == 302, r.text
    done = c.get(r.headers["location"], follow_redirects=False)
    assert done.status_code == 302, done.text
    return done


class RecordingWorkspace(StubWorkspaceProvider):
    def __init__(self, *, revoke_ok: bool = True, revoke_raises: bool = False) -> None:
        super().__init__()
        self.revoked: list[str] = []
        self.refresh_calls = 0
        self.revoke_ok = revoke_ok
        self.revoke_raises = revoke_raises

    def revoke(self, token: str) -> bool:
        self.revoked.append(token)
        if self.revoke_raises:
            raise RuntimeError("revoke endpoint down")
        return self.revoke_ok

    def refresh(self, refresh_token: str):
        self.refresh_calls += 1
        return super().refresh(refresh_token)


def test_disconnect_revokes_provider_token_and_audits(client):
    ws = RecordingWorkspace()
    app.state.workspace_provider = ws
    connect(client)
    r = client.delete("/api/connectors/google")
    assert r.status_code == 200 and r.json() == {"provider": "google", "disconnected": True}
    # 리프레시 토큰 우선으로 철회 요청 (토큰 원문은 응답에 없음)
    assert ws.revoked == ["stub-google-refresh-token-0001"]
    assert client.get("/api/connectors/status").json()["connectors"][0]["connected"] is False
    audit = client.get("/api/connectors/audit").json()["items"]
    actions = {(a["action"], a["provider"], a["ok"]) for a in audit}
    assert ("connected", "google", True) in actions
    disconnected = [a for a in audit if a["action"] == "disconnected"][0]
    assert disconnected["revoked"] is True
    raw = client.get("/api/connectors/audit").text
    assert "stub-google-refresh-token-0001" not in raw
    assert "stub-google-access-token-0001" not in raw


def test_disconnect_still_clears_local_token_when_revoke_fails(client):
    ws = RecordingWorkspace(revoke_raises=True)
    app.state.workspace_provider = ws
    connect(client)
    r = client.delete("/api/connectors/google")
    assert r.status_code == 200 and r.json()["disconnected"] is True
    assert client.get("/api/connectors/status").json()["connectors"][0]["connected"] is False
    audit = client.get("/api/connectors/audit").json()["items"]
    assert [a for a in audit if a["action"] == "disconnected"][0]["revoked"] is False


def test_revoke_not_successful_is_recorded_as_false(client):
    ws = RecordingWorkspace(revoke_ok=False)
    app.state.workspace_provider = ws
    connect(client)
    assert client.delete("/api/connectors/google").status_code == 200
    audit = client.get("/api/connectors/audit").json()["items"]
    assert [a for a in audit if a["action"] == "disconnected"][0]["revoked"] is False


def test_google_revoke_http_adapter_sends_token_to_revoke_endpoint():
    calls = []

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout=None):
        calls.append(req)
        return Resp()

    p = GoogleWorkspaceProvider("cid", "fake-client-secret", opener=opener)
    assert p.revoke("refresh-token-abc") is True
    assert calls[0].full_url == GOOGLE_REVOKE_URL
    assert calls[0].get_method() == "POST"
    body = calls[0].data.decode()
    assert "token=refresh-token-abc" in body
    assert "fake-client-secret" not in body and "fake-client-secret" not in calls[0].full_url


def test_google_revoke_http_error_returns_false():
    import urllib.error

    def opener(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, None)

    p = GoogleWorkspaceProvider("cid", "secret", opener=opener)
    assert p.revoke("some-token") is False
    assert p.revoke("") is False


def _expired_bundle():
    now = datetime.now(UTC)
    return tokens.TokenBundle(
        access_token="stub-google-access-token-0001",
        refresh_token="stub-google-refresh-token-0001",
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
        expires_at=now - timedelta(minutes=5),
        connected_at=now - timedelta(hours=2),
    )


def test_refresh_failure_marks_reauth_required_and_keeps_reconnect_path(client):
    ws = RecordingWorkspace()
    app.state.workspace_provider = ws
    connect(client)
    key = tokens.connector_key(get_settings())
    tokens.save_token(app.state.store, "google", _expired_bundle(), key)

    def fails(_refresh_token):
        raise WorkspaceError("invalid_grant", 400, "oauth_invalid_grant")

    ws.refresh = fails  # type: ignore[method-assign]
    r = client.get("/api/connectors/drive/files")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "reauth_required"
    assert body["reason"] == "oauth_invalid_grant"
    assert body["reconnect_url"] == "/api/connectors/google/connect"

    status = client.get("/api/connectors/status").json()["connectors"][0]
    assert status["connected"] is True and status["needs_reauth"] is True
    assert status["reauth_reason"] == "oauth_invalid_grant"
    audit = client.get("/api/connectors/audit").json()["items"]
    assert any(a["action"] == "reauth_required" and a["ok"] is False for a in audit)

    # 다시 연결하면 reauth 표시가 사라진다
    connect(client)
    status2 = client.get("/api/connectors/status").json()["connectors"][0]
    assert status2["needs_reauth"] is False and status2["reauth_reason"] is None


def test_expired_without_refresh_token_marks_reauth(client):
    connect(client)
    key = tokens.connector_key(get_settings())
    bundle = _expired_bundle()
    bundle.refresh_token = None
    tokens.save_token(app.state.store, "google", bundle, key)
    r = client.get("/api/connectors/drive/files")
    assert r.status_code == 409 and r.json()["error"] == "reauth_required"
    assert r.json()["reconnect_url"] == "/api/connectors/google/connect"
    assert client.get("/api/connectors/status").json()["connectors"][0]["needs_reauth"] is True


def test_successful_refresh_replaces_token(client):
    ws = RecordingWorkspace()
    app.state.workspace_provider = ws
    connect(client)
    key = tokens.connector_key(get_settings())
    tokens.save_token(app.state.store, "google", _expired_bundle(), key)
    r = client.get("/api/connectors/drive/files")
    assert r.status_code == 200, r.text
    assert ws.refresh_calls == 1
    bundle = tokens.load_token(app.state.store, "google", key)
    assert bundle is not None and bundle.access_token == "stub-google-access-token-0002"
    assert bundle.refresh_token == "stub-google-refresh-token-0001"
    assert client.get("/api/connectors/status").json()["connectors"][0]["needs_reauth"] is False


# ---------------- redirect URI 검증 ----------------


@pytest.mark.parametrize(
    "bad",
    [
        "http://api.example.org/api/connectors/google/callback",  # 운영 https 아님
        "https://evil.example/api/connectors/google/callback",  # 다른 호스트
        "https://user:pass@api.example.org/api/connectors/google/callback",
        "https://api.example.org/api/connectors/google/callback?x=1",
        "https://api.example.org/api/connectors/google/callback#frag",
        "https://api.example.org:8443/api/connectors/google/callback",
        "/relative/callback",
    ],
)
def test_validate_redirect_uri_rejects_unsafe_values_in_production(bad):
    with pytest.raises(WorkspaceError) as e:
        validate_redirect_uri(bad, production=True, app_base_url="https://api.example.org")
    assert e.value.code == "invalid_redirect_uri" and e.value.status == 503


def test_validate_redirect_uri_accepts_exact_origin_and_dev_http():
    ok = "https://api.example.org/api/connectors/google/callback"
    assert validate_redirect_uri(ok, production=True, app_base_url="https://api.example.org") == ok
    assert validate_redirect_uri("http://127.0.0.1:8000/cb", production=False) == (
        "http://127.0.0.1:8000/cb"
    )
    with pytest.raises(WorkspaceError):
        validate_redirect_uri("ftp://api.example.org/cb", production=False)


def test_production_connect_rejects_http_app_base_url(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "production_mode", True)
    monkeypatch.setattr(s, "app_base_url", "http://api.example.org")
    r = client.get("/api/connectors/google/connect", follow_redirects=False)
    assert r.status_code == 503 and r.json()["error"] == "invalid_redirect_uri"


def test_production_redirect_uri_is_app_base_url_even_with_other_host_header(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "production_mode", True)
    monkeypatch.setattr(s, "app_base_url", "https://api.example.org")
    r = client.get(
        "/api/connectors/google/connect", headers={"host": "evil.example"}, follow_redirects=False
    )
    assert r.status_code == 302
    assert r.headers["location"].startswith(
        "https://api.example.org/api/connectors/google/callback?"
    )
