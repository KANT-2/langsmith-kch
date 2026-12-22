"""G03 MCP 보완: 서버 수정 · 도구 스키마/인자 검증 · 프로토콜 협상 · 감사 기록 · 상대 주소 확인."""

import json

import pytest

from app.connectors import mcp
from app.main import app


class FakeResp:
    def __init__(self, payload, headers=None):
        self.payload = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers = headers or {}

    def read(self, n: int = -1) -> bytes:
        return self.payload if n < 0 else self.payload[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


TOOL = {
    "name": "get_status",
    "description": "상태 조회",
    "risk": "read",
    "input_schema": {
        "type": "object",
        "properties": {
            "q": {"type": "string", "maxLength": 20},
            "limit": {"type": "integer", "minimum": 1, "maximum": 5},
            "mode": {"type": "string", "enum": ["a", "b"]},
        },
        "required": ["q"],
        "additionalProperties": False,
    },
}


def _create(c, **kw):
    body = {
        "name": "demo",
        "url": "stub://demo",
        "tools": [TOOL, {"name": "list_files", "risk": "read"}, {"name": "send_message"}],
        "allowlist": ["get_status", "list_files"],
    }
    body.update(kw)
    return c.post("/api/connectors/mcp/servers", json=body)


def test_tool_schema_is_validated_on_registration_and_exposed(client):
    r = _create(client)
    assert r.status_code == 201, r.text
    view = r.json()
    tool = {t["name"]: t for t in view["tools"]}["get_status"]
    assert tool["input_schema"]["required"] == ["q"]
    assert tool["required_fields"] == ["q"]

    bad_name = _create(client, tools=[{"name": "bad name!", "risk": "read"}])
    assert bad_name.status_code == 422 and bad_name.json()["error"] == "invalid_tool_schema"
    bad_schema = _create(client, tools=[{"name": "get_x", "risk": "read", "input_schema": ["x"]}])
    assert bad_schema.status_code == 422  # 입력 모양 검증(Pydantic)
    huge_schema = _create(
        client,
        tools=[
            {"name": "get_x", "risk": "read", "input_schema": {"type": "object", "x": "가" * 9000}}
        ],
    )
    assert huge_schema.status_code == 422 and huge_schema.json()["error"] == "invalid_tool_schema"
    non_object = _create(
        client, tools=[{"name": "get_x", "risk": "read", "input_schema": {"type": "array"}}]
    )
    assert non_object.status_code == 422
    too_big = _create(
        client,
        tools=[
            {
                "name": "get_x",
                "risk": "read",
                "input_schema": {"type": "object", "description": "가" * 5000},
            }
        ],
    )
    assert too_big.status_code == 422 and too_big.json()["error"] == "invalid_tool_schema"


def test_call_validates_arguments_against_input_schema(client):
    sid = _create(client).json()["server_id"]
    url = f"/api/connectors/mcp/{sid}/call"
    ok = client.post(url, json={"tool": "get_status", "arguments": {"q": "now", "limit": 2}})
    assert ok.status_code == 200, ok.text
    assert client.post(url, json={"tool": "get_status"}).status_code == 422  # 필수 인자 없음
    wrong_type = client.post(url, json={"tool": "get_status", "arguments": {"q": 5}})
    assert wrong_type.status_code == 422 and wrong_type.json()["error"] == "invalid_arguments"
    too_long = client.post(url, json={"tool": "get_status", "arguments": {"q": "가" * 21}})
    assert too_long.status_code == 422
    enum_bad = client.post(url, json={"tool": "get_status", "arguments": {"q": "x", "mode": "c"}})
    assert enum_bad.status_code == 422
    extra = client.post(url, json={"tool": "get_status", "arguments": {"q": "x", "unknown": 1}})
    assert extra.status_code == 422
    # 스키마가 없는 도구는 기존처럼 허용
    assert client.post(url, json={"tool": "list_files", "arguments": {"any": 1}}).status_code == 200


def test_update_server_changes_fields_and_revalidates(client):
    created = _create(client, auth_token="secret-mcp-token-123456").json()
    sid = created["server_id"]
    assert created["auth_masked"] == "secr…3456"
    r = client.patch(
        f"/api/connectors/mcp/servers/{sid}",
        json={
            "name": "renamed",
            "allowlist": ["list_files"],
            "auth_token": "rotated-mcp-token-999999",
        },
    )
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["name"] == "renamed" and view["allowlist"] == ["list_files"]
    assert view["auth_masked"] == "rota…9999" and view["updated_at"]
    assert view["created_at"] == created["created_at"]
    stored = app.state.store.get_doc("mcp_server", sid)[1]
    assert "rotated-mcp-token-999999" not in json.dumps(stored)
    assert "secret-mcp-token-123456" not in json.dumps(stored)
    assert (
        client.post(f"/api/connectors/mcp/{sid}/call", json={"tool": "get_status"}).status_code
        == 403
    )
    assert (
        client.post(f"/api/connectors/mcp/{sid}/call", json={"tool": "list_files"}).status_code
        == 200
    )

    # 토큰 지우기
    cleared = client.patch(f"/api/connectors/mcp/servers/{sid}", json={"clear_auth": True})
    assert cleared.status_code == 200 and cleared.json()["auth_masked"] is None
    assert "auth_encrypted" not in app.state.store.get_doc("mcp_server", sid)[1]

    # 검증 실패
    assert (
        client.patch("/api/connectors/mcp/servers/mcp-missing", json={"name": "x"}).status_code
        == 404
    )
    bad_url = client.patch(
        f"/api/connectors/mcp/servers/{sid}", json={"url": "https://10.0.0.1/rpc"}
    )
    assert bad_url.status_code == 422 and bad_url.json()["error"] == "invalid_server_url"
    bad_allow = client.patch(f"/api/connectors/mcp/servers/{sid}", json={"allowlist": ["ghost"]})
    assert bad_allow.status_code == 422 and bad_allow.json()["error"] == "invalid_allowlist"
    # 도구 목록에서 빠진 도구를 허용목록에 남기면 거절된다
    dropped = client.patch(
        f"/api/connectors/mcp/servers/{sid}",
        json={
            "tools": [{"name": "get_status", "risk": "read"}],
            "allowlist": ["get_status", "list_files"],
        },
    )
    assert dropped.status_code == 422


def test_protocol_negotiation_validation_and_headers(client, monkeypatch):
    bad = _create(client, protocol_version="2099-01-01")
    assert bad.status_code == 422 and bad.json()["error"] == "unsupported_protocol_version"
    good = _create(client, protocol_version="2025-06-18")
    assert good.status_code == 201 and good.json()["protocol_version"] == "2025-06-18"

    calls = []

    class Resp(FakeResp):
        pass

    def opener(req, timeout=None):
        rpc = json.loads(req.data.decode())
        calls.append((rpc["method"], req.headers.get("Mcp-protocol-version")))
        if rpc["method"] == "initialize":
            result = {
                "protocolVersion": "2025-03-26",
                "serverInfo": {"name": "demo"},
                "capabilities": {},
            }
        elif rpc["method"] == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "search_docs",
                        "annotations": {"readOnlyHint": True},
                        "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
                    }
                ]
            }
        else:
            result = {"content": [{"type": "text", "text": "ok"}]}
        return Resp({"jsonrpc": "2.0", "id": rpc["id"], "result": result}, headers={})

    monkeypatch.setitem(app.state._state, "mcp_opener", opener)
    r = client.post("/api/connectors/mcp/discover", json={"url": "https://mcp.example.com/rpc"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["protocol_version"] == "2025-03-26"
    assert body["tools"][0]["input_schema"]["properties"]["q"]["type"] == "string"
    assert calls == [("initialize", None), ("tools/list", "2025-03-26")]

    def old_server(req, timeout=None):
        rpc = json.loads(req.data.decode())
        return Resp(
            {"jsonrpc": "2.0", "id": rpc["id"], "result": {"protocolVersion": "1999-01-01"}}
        )

    monkeypatch.setitem(app.state._state, "mcp_opener", old_server)
    bad_proto = client.post(
        "/api/connectors/mcp/discover", json={"url": "https://mcp.example.com/rpc"}
    )
    assert bad_proto.status_code == 502
    assert bad_proto.json()["error"] == "unsupported_protocol_version"


def test_actual_call_and_blocked_attempts_are_audited_without_argument_values(client, monkeypatch):
    sid = _create(client).json()["server_id"]
    url = f"/api/connectors/mcp/{sid}/call"
    secret_arg = "argument-secret-value-xyz"
    ok = client.post(url, json={"tool": "get_status", "arguments": {"q": secret_arg[:5]}})
    assert ok.status_code == 200
    assert ok.json()["audit_id"].startswith("mcpaudit-")
    blocked = client.post(url, json={"tool": "send_message", "arguments": {}})
    assert blocked.status_code == 403
    missing = client.post(url, json={"tool": "nope"})
    assert missing.status_code == 403
    invalid = client.post(url, json={"tool": "get_status", "arguments": {"q": 1}})
    assert invalid.status_code == 422

    audit = client.get("/api/connectors/mcp/audit").json()["items"]
    assert len(audit) == 4
    by_code = {a["error_code"]: a for a in audit}
    assert by_code["unknown_tool"]["ok"] is False
    assert by_code["dangerous_tool_blocked"]["ok"] is False
    assert by_code["invalid_arguments"]["ok"] is False
    success = [a for a in audit if a["ok"]][0]
    assert success["audit_id"] == ok.json()["audit_id"] and success["tool"] == "get_status"
    assert success["args_sha256"] and success["args_bytes"] > 0
    # 인자 원문은 감사 기록에 남기지 않는다
    assert secret_arg not in client.get("/api/connectors/mcp/audit").text


def test_verify_peer_blocks_private_address_and_allows_public():
    class Sock:
        def __init__(self, peer):
            self.peer = peer

        def getpeername(self):
            return (self.peer, 443)

    class Raw:
        def __init__(self, peer):
            self._sock = Sock(peer)

    class Fp:
        def __init__(self, peer):
            self.raw = Raw(peer)

    class Resp:
        def __init__(self, peer):
            self.fp = Fp(peer)
            self.closed = False

        def close(self):
            self.closed = True

    private = Resp("10.0.0.5")
    with pytest.raises(mcp.MCPError) as e:
        mcp._verify_peer(private)
    assert e.value.code == "invalid_server_url" and private.closed is True
    mcp._verify_peer(Resp("93.184.216.34"))  # 공인 주소는 통과
    mcp._verify_peer(FakeResp({}))  # 소켓을 꺼낼 수 없는 대역은 통과


def test_http_call_sends_protocol_header_and_retries_once(client, monkeypatch):
    created = client.post(
        "/api/connectors/mcp/servers",
        json={
            "name": "remote",
            "url": "https://mcp.example.com/rpc",
            "tools": [TOOL],
            "allowlist": ["get_status"],
            "protocol_version": "2025-06-18",
        },
    )
    sid = created.json()["server_id"]
    calls = []

    def flaky(req, timeout=None):
        calls.append(req)
        if len(calls) == 1:
            raise TimeoutError("timeout")
        rpc = json.loads(req.data.decode())
        result = {"content": [{"type": "text", "text": "ok"}], "isError": False}
        return FakeResp({"jsonrpc": "2.0", "id": rpc["id"], "result": result})

    monkeypatch.setitem(app.state._state, "mcp_opener", flaky)
    r = client.post(
        f"/api/connectors/mcp/{sid}/call", json={"tool": "get_status", "arguments": {"q": "now"}}
    )
    assert r.status_code == 200, r.text
    assert len(calls) == 2
    assert calls[0].headers.get("Mcp-protocol-version") == "2025-06-18"
    audit = client.get("/api/connectors/mcp/audit").json()["items"]
    assert audit[0]["ok"] is True and audit[0]["args_sha256"]
