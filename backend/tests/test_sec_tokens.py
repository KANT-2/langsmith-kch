"""운영 보안 검증 ② 연결 토큰 암호화·마스킹·키 누락 시 실패 + 외부 연결(MCP) 주소 격리.

가짜 토큰·가짜 opener·가짜 DNS만 쓴다 (네트워크·실제 키 없음).
"""

import http.server
import json
import logging
import socket
import threading
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.connectors import mcp, tokens
from app.main import app
from tests.test_auth import auth_env as auth_env  # 메모리·Postgres 양쪽 fixture
from tests.test_auth import guest

FAKE_ACCESS = "stub-google-access-token-0001"
FAKE_REFRESH = "stub-google-refresh-token-0001"


def _connect(c: TestClient) -> None:
    r = c.get("/api/connectors/google/connect", follow_redirects=False)
    assert c.get(r.headers["location"], follow_redirects=False).status_code == 302


# ---------------- 암호화 ----------------


def test_encrypt_roundtrip_tamper_and_wrong_key():
    key = "k" * 40
    a, b = tokens.encrypt("secret-value-123", key), tokens.encrypt("secret-value-123", key)
    assert a["nonce"] != b["nonce"] and a["ciphertext"] != b["ciphertext"]  # 매번 다른 nonce
    assert "secret-value-123" not in json.dumps(a)
    assert tokens.decrypt(a, key) == "secret-value-123"
    for field in ("ciphertext", "tag", "nonce"):
        bad = dict(a)
        flipped = int(bad[field][0], 16) ^ 1
        bad[field] = f"{flipped:x}{bad[field][1:]}"
        with pytest.raises(ValueError):
            tokens.decrypt(bad, key)
    with pytest.raises(ValueError):
        tokens.decrypt(a, "x" * 40)  # 다른 키
    with pytest.raises(ValueError):
        tokens.decrypt({**a, "alg": "none"}, key)  # 알고리즘 바꿔치기


def test_wrong_key_makes_stored_token_unusable_not_plaintext(auth_env, monkeypatch):
    c = guest()
    _connect(c)
    store = app.state.sessions.get(c.cookies.get("kch_session"))
    hit = store.get_doc("connector_token", "google")
    assert FAKE_ACCESS not in json.dumps(hit[1]) and FAKE_REFRESH not in json.dumps(hit[1])
    monkeypatch.setattr(get_settings(), "connector_token_key", "rotated-" + "z" * 32)
    r = c.get("/api/connectors/drive/files")
    assert r.status_code == 409 and r.json()["error"] == "not_connected"


def _prod(**over) -> Settings:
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


def test_production_key_never_falls_back():
    assert tokens.connector_key(_prod()) == "k" * 32
    for bad in ("", "short-key", "s" * 32):  # 없음 · 32바이트 미만 · OAuth 비밀과 같음
        with pytest.raises(tokens.ConnectorKeyMissing):
            tokens.connector_key(_prod(connector_token_key=bad))
    # 개발에서만 대체 키 (운영 아님)
    dev = Settings(_env_file=None, connector_token_key="", google_oauth_client_secret="")
    assert tokens.connector_key(dev) == tokens._LOCAL_FALLBACK_KEY


def test_production_without_key_refuses_to_store_tokens(auth_env, monkeypatch):
    s = get_settings()
    c = guest()
    monkeypatch.setattr(s, "production_mode", True)
    monkeypatch.setattr(s, "connector_token_key", "")
    r = c.get("/api/connectors/google/connect", follow_redirects=False)
    done = c.get(r.headers["location"], follow_redirects=False)
    assert done.status_code == 503 and done.json()["error"] == "connector_key_missing"
    store = app.state.sessions.get(c.cookies.get("kch_session"))
    assert store.get_doc("connector_token", "google") is None  # 평문·대체 키로 저장하지 않음
    made = c.post(
        "/api/connectors/mcp/servers",
        json={"name": "x", "url": "stub://x", "auth_token": "mcp-secret-0123456789"},
    )
    assert made.status_code == 503


# ---------------- 마스킹 ----------------


def test_tokens_never_in_responses_or_logs(auth_env, caplog):
    caplog.set_level(logging.DEBUG)
    c = guest()
    r = c.get("/api/connectors/google/connect", follow_redirects=False)
    done = c.get(r.headers["location"], follow_redirects=False)
    bodies = [r.text, done.text, json.dumps(dict(done.headers))]
    for path in (
        "/api/connectors/status",
        "/api/connectors/calendar/events",
        "/api/connectors/drive/files",
    ):
        got = c.get(path)
        assert got.status_code == 200, (path, got.text)
        bodies.append(got.text)
    bodies.append(c.post("/api/connectors/gmail/sync", json={}).text)
    made = c.post(
        "/api/connectors/mcp/servers",
        json={
            "name": "m",
            "url": "stub://m",
            "tools": [{"name": "get_status", "risk": "read"}],
            "allowlist": ["get_status"],
            "auth_token": "mcp-secret-0123456789",
        },
    )
    bodies += [made.text, c.get("/api/connectors/mcp/servers").text]
    joined = "\n".join(bodies)
    for secret in (FAKE_ACCESS, FAKE_REFRESH, "mcp-secret-0123456789"):
        assert secret not in joined
        assert all(secret not in rec.getMessage() for rec in caplog.records)
    assert json.loads(made.text)["auth_masked"] == "mcp-…6789"


def test_short_secrets_are_fully_masked():
    assert tokens.mask_token("abc123def") == "••••"  # 9글자: 앞뒤 4글자면 8/9가 드러난다
    assert tokens.mask_token("fifteen-chars-x") == "••••"
    assert tokens.mask_token(None) is None


def test_disconnect_deletes_ciphertext_and_blocks_use(auth_env):
    c = guest()
    _connect(c)
    assert c.delete("/api/connectors/google").json() == {"provider": "google", "disconnected": True}
    store = app.state.sessions.get(c.cookies.get("kch_session"))
    assert store.get_doc("connector_token", "google") is None
    assert c.get("/api/connectors/drive/files").json()["error"] == "not_connected"
    assert c.delete("/api/connectors/google").status_code == 404


# ---------------- MCP 주소: SSRF 차단 ----------------


@pytest.mark.parametrize(
    "url",
    [
        "https://127.1/rpc",
        "https://2130706433/rpc",
        "https://0x7f.0.0.1/rpc",
        "https://[::ffff:127.0.0.1]/rpc",
        "https://[::ffff:a9fe:a9fe]/rpc",
        "https://169.254.169.254/latest",
        "https://100.64.0.1/rpc",
        "https://0.0.0.0/rpc",
        "https://[::]/rpc",
        "https://metadata.google.internal/rpc",
        "https://svc.localhost/rpc",
        "https://mcp.example.com:99999/rpc",
    ],
)
def test_mcp_rejects_internal_and_obfuscated_addresses(url):
    with pytest.raises(mcp.MCPError) as e:
        mcp.validate_server_url(url)
    assert e.value.code == "invalid_server_url"


def test_mcp_public_names_still_allowed():
    assert mcp.validate_server_url("https://mcp.example.com/rpc") == (
        "http",
        "https://mcp.example.com/rpc",
    )
    assert mcp.validate_server_url("https://8.8.8.8/rpc")[0] == "http"


def _fake_dns(addr: str):
    def resolve(host, port, type=0):  # noqa: A002
        family = socket.AF_INET6 if ":" in addr else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (addr, port))]

    return resolve


@pytest.mark.parametrize("addr", ["10.0.0.5", "169.254.169.254", "127.0.0.1", "fd00::1"])
def test_mcp_call_rechecks_dns_before_connecting(auth_env, monkeypatch, addr):
    c = guest()
    sid = c.post(
        "/api/connectors/mcp/servers",
        json={
            "name": "rebind",
            "url": "https://mcp.example.com/rpc",
            "tools": [{"name": "get_status", "risk": "read"}],
            "allowlist": ["get_status"],
            "auth_token": "mcp-secret-0123456789",
        },
    ).json()["server_id"]
    opened = []
    monkeypatch.setattr(mcp.socket, "getaddrinfo", _fake_dns(addr))
    monkeypatch.setattr(mcp._NO_REDIRECT_OPENER, "open", lambda *a, **k: opened.append(a))
    monkeypatch.delattr(app.state, "mcp_opener", raising=False)
    r = c.post(f"/api/connectors/mcp/{sid}/call", json={"tool": "get_status"})
    assert r.status_code == 422 and r.json()["error"] == "invalid_server_url"
    assert opened == []  # 연결 자체를 하지 않는다


def test_mcp_call_with_public_dns_uses_no_redirect_opener(auth_env, monkeypatch):
    c = guest()
    sid = c.post(
        "/api/connectors/mcp/servers",
        json={
            "name": "ok",
            "url": "https://mcp.example.com/rpc",
            "tools": [{"name": "get_status", "risk": "read"}],
            "allowlist": ["get_status"],
        },
    ).json()["server_id"]
    opened = []

    class _R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __init__(self, rid):
            self.rid = rid

        def read(self, n=-1):
            result = {"content": [{"type": "text", "text": "hi"}]}
            return json.dumps({"jsonrpc": "2.0", "id": self.rid, "result": result}).encode()

    def fake_open(req, timeout=None):
        opened.append(req.full_url)
        return _R(json.loads(req.data.decode())["id"])

    monkeypatch.setattr(mcp.socket, "getaddrinfo", _fake_dns("93.184.216.34"))
    monkeypatch.setattr(mcp._NO_REDIRECT_OPENER, "open", fake_open)
    monkeypatch.delattr(app.state, "mcp_opener", raising=False)
    r = c.post(f"/api/connectors/mcp/{sid}/call", json={"tool": "get_status"})
    assert r.status_code == 200, r.text
    assert opened == ["https://mcp.example.com/rpc"]


def test_mcp_redirects_are_not_followed():
    """로컬 루프백 서버(외부 아님)가 302를 줘도 따라가지 않고 Authorization도 넘기지 않는다."""
    hits: list[tuple[str, str | None]] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            # Drain the request before closing so Windows cannot reset a pending send.
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            hits.append((self.path, self.headers.get("Authorization")))
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST  # noqa: N815

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), mcp._NoRedirect)
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/rpc",
            data=b"{}",
            headers={"Authorization": "Bearer fake-mcp-token"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as e:
            opener.open(req, timeout=5)
        with e.value as response:
            assert response.code == 302
    finally:
        srv.shutdown()
        t.join()
        srv.server_close()
    assert hits == [("/rpc", "Bearer fake-mcp-token")]  # /stolen 으로는 가지 않았다
    assert any(isinstance(h, mcp._NoRedirect) for h in mcp._NO_REDIRECT_OPENER.handlers)
