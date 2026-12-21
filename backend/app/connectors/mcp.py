"""MCP 클라이언트 (Wave 4 / 08).

- 등록한 MCP 서버와 도구를 세션 저장소 docs(kind=`mcp_server`)에 둔다
- 호출 전에 ① 서버에 선언된 도구인지 ② 허용목록(allowlist)에 있는지 ③ 읽기 전용인지
  (이름·설명·위험도) 검사한다. 위험 도구(발송·쓰기·삭제·결제 등)는 절대 호출하지 않는다
- URL은 https 또는 로컬·테스트용 stub:// 만 허용한다 (사설 IP·localhost·http 차단)
  · 숫자 축약 IPv4(127.1, 2130706433 등)·IPv4-mapped IPv6도 공인(global) 주소만
  · 실제 호출 직전에 DNS로 푼 주소도 모두 공인 주소인지 다시 본다 (도메인→내부 IP 우회 차단)
  · 리다이렉트는 따라가지 않는다 (내부 주소로 튕기기·인증 토큰을 다른 호스트로 넘기기 차단)
  · 남는 위험: 검사와 연결 사이 DNS 재바인딩 (운영에서는 송신 방화벽으로 사설 대역 차단 권장)
- 서버 인증 토큰은 암호화 저장하고 응답에는 마스킹 값만 보여 준다
- 실제 호출은 HTTP JSON-RPC 2.0 `tools/call`. stub:// 서버는 네트워크 없이 같은 모양의 응답
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

from app.approval.store import new_id
from app.connectors import tokens

MCP_SERVER = "mcp_server"

READ_PREFIXES = {
    "get",
    "list",
    "search",
    "read",
    "fetch",
    "describe",
    "query",
    "lookup",
    "check",
    "resolve",
    "find",
    "view",
    "show",
    "count",
    "status",
}
DANGER_TOKENS = {
    "send",
    "post",
    "publish",
    "write",
    "create",
    "update",
    "patch",
    "delete",
    "remove",
    "drop",
    "destroy",
    "transfer",
    "pay",
    "payment",
    "purchase",
    "order",
    "cancel",
    "revoke",
    "submit",
    "execute",
    "exec",
    "shell",
    "command",
    "run",
    "install",
    "uninstall",
    "admin",
    "invite",
    "share",
    "grant",
    "upload",
    "modify",
    "set",
    "put",
    "move",
    "rename",
    "approve",
    "confirm",
    "signin",
    "login",
    "wire",
    "refund",
}
_TOKEN_SPLIT = re.compile(r"[^a-zA-Z0-9]+|(?<=[a-z0-9])(?=[A-Z])")
MAX_ARGUMENT_BYTES = 16 * 1024


class MCPError(Exception):
    """의도한 거절 (HTTP 코드 + code + detail)."""

    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


def name_tokens(name: str) -> list[str]:
    return [t for t in _TOKEN_SPLIT.split(name or "") if t]


def is_dangerous_name(name: str) -> bool:
    tokens = {t.lower() for t in name_tokens(name)}
    return bool(tokens & DANGER_TOKENS)


def is_read_only(name: str, risk: str | None = None) -> bool:
    """읽기 전용 판단: 위험한 이름은 무조건 제외, 그리고 명시 선언(risk='read' 또는 MCP
    annotations.readOnlyHint=true → 등록 시 risk='read'로 저장)이 있어야 한다.

    도구 이름(get_·list_ 등)만으로는 읽기 전용이라고 보지 않는다 (1222 MCP 개선 3).
    """
    if is_dangerous_name(name):
        return False
    return risk == "read"


def blocked_reason(name: str, risk: str | None = None) -> str | None:
    if is_dangerous_name(name):
        return "dangerous_tool_blocked"
    if risk is not None and risk != "read":
        return "write_tool_blocked"
    if not is_read_only(name, risk):
        return "not_read_only"
    return None


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


def _literal_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """IP 주소 모양이면 그 주소. inet_aton은 127.1·0x7f.1·2130706433 같은 축약형도 푼다."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except (OSError, ValueError):
        return None


def check_resolved_host(host: str, port: int, resolver: Any = None) -> None:
    """DNS로 푼 주소가 하나라도 공인 주소가 아니면 거절한다 (호출 직전)."""
    resolve = resolver or socket.getaddrinfo
    try:
        infos = resolve(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise MCPError(502, "mcp_call_failed", "MCP 서버 주소를 찾지 못했어요") from e
    addrs = {info[4][0] for info in infos}
    if not addrs:
        raise MCPError(502, "mcp_call_failed", "MCP 서버 주소를 찾지 못했어요")
    for addr in addrs:
        try:
            ip = ipaddress.ip_address(addr.split("%", 1)[0])
        except ValueError:
            ip = None
        if ip is None or _blocked_ip(ip):
            raise MCPError(422, "invalid_server_url", "내부 주소로는 연결할 수 없어요")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """3xx를 따라가지 않는다 → HTTPError(URLError)로 끝난다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirect)


def _guarded_open(req: urllib.request.Request, timeout: float):
    """기본 전송: 호출 직전 DNS 검사 + 리다이렉트 없음."""
    parts = urllib.parse.urlsplit(req.full_url)
    check_resolved_host(parts.hostname or "", parts.port or 443)
    return _NO_REDIRECT_OPENER.open(req, timeout=timeout)


def validate_server_url(url: str) -> tuple[str, str]:
    """(transport, url). https 또는 stub:// 만 허용, 사설 IP·localhost·자격증명 차단."""
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme == "stub":
        if not parsed.netloc:
            raise MCPError(422, "invalid_server_url", "stub:// 뒤에 서버 이름이 필요해요")
        return "stub", raw
    if parsed.scheme != "https":
        raise MCPError(
            422, "invalid_server_url", "MCP 서버 주소는 https:// 여야 해요 (로컬은 stub://)"
        )
    if not parsed.hostname or parsed.username or parsed.password:
        raise MCPError(422, "invalid_server_url", "MCP 서버 주소에 호스트만 넣어 주세요")
    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(
        (".local", ".localhost", ".internal")
    ):
        raise MCPError(422, "invalid_server_url", "내부 주소로는 연결할 수 없어요")
    ip = _literal_ip(host)
    if ip is not None and _blocked_ip(ip):
        raise MCPError(422, "invalid_server_url", "내부 주소로는 연결할 수 없어요")
    try:
        parsed.port  # noqa: B018 — 잘못된 포트면 ValueError
    except ValueError as e:
        raise MCPError(422, "invalid_server_url", "MCP 서버 포트가 올바르지 않아요") from e
    return "http", raw


def _public_tool(tool: dict[str, Any], allowlist: list[str]) -> dict[str, Any]:
    name = str(tool.get("name") or "")
    risk = tool.get("risk")
    reason = blocked_reason(name, risk)
    in_allow = name in allowlist  # 빈 허용목록 = 아무것도 허용하지 않음 (기본 차단)
    allowed = reason is None and in_allow
    if reason is None and not in_allow:
        reason = "not_in_allowlist"
    return {
        "name": name,
        "description": str(tool.get("description") or ""),
        "risk": risk,
        "read_only": is_read_only(name, risk),
        "allowed": allowed,
        "reason": reason,
    }


def _view(body: dict[str, Any]) -> dict[str, Any]:
    allowlist = [str(x) for x in body.get("allowlist") or []]
    tools = [_public_tool(t, allowlist) for t in body.get("tools") or []]
    return {
        "server_id": body["server_id"],
        "name": body["name"],
        "url": body["url"],
        "transport": body["transport"],
        "tools": tools,
        "allowlist": allowlist,
        "auth_masked": body.get("auth_masked"),
        "created_at": body["created_at"],
    }


def list_servers(store) -> list[dict[str, Any]]:
    return [_view(body) for _, _, body in store.list_docs(MCP_SERVER)]


def get_server(store, server_id: str) -> dict[str, Any]:
    hit = store.get_doc(MCP_SERVER, server_id)
    if hit is None:
        raise MCPError(404, "not_found", f"MCP 서버 없음: {server_id}")
    return hit[1]


def create_server(
    store,
    *,
    name: str,
    url: str,
    transport: str,
    tools: list[dict[str, Any]],
    allowlist: list[str] | None,
    auth_token: str | None,
    key_material: str,
    max_servers: int = 10,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise MCPError(422, "invalid_server", "서버 이름을 적어 주세요")
    detected_transport, clean_url = validate_server_url(url)
    if transport == "stub" and detected_transport != "stub":
        raise MCPError(422, "invalid_server", "stub 전송은 stub:// 주소에만 쓸 수 있어요")
    if detected_transport == "stub":
        transport = "stub"
    existing = store.list_docs(MCP_SERVER)
    if len(existing) >= max_servers:
        raise MCPError(409, "too_many_servers", f"MCP 서버는 {max_servers}개까지 등록할 수 있어요")
    clean_tools: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for tool in tools:
        tool_name = str(tool.get("name") or "").strip()
        if not tool_name or tool_name in seen_names:
            continue
        seen_names.add(tool_name)
        risk = tool.get("risk")
        annotations = tool.get("annotations") or {}
        if risk is None and annotations.get("readOnlyHint") is True:
            risk = "read"
        if annotations.get("destructiveHint") is True:
            risk = "write"
        clean_tools.append(
            {"name": tool_name, "description": str(tool.get("description") or ""), "risk": risk}
        )
    if allowlist is not None:
        unknown = [item for item in allowlist if item not in seen_names]
        if unknown:
            raise MCPError(
                422,
                "invalid_allowlist",
                f"허용목록에 서버에 없는 도구가 있어요: {', '.join(unknown[:5])}",
            )
        clean_allow = list(dict.fromkeys(str(x) for x in allowlist))
    else:
        clean_allow = []
    body: dict[str, Any] = {
        "server_id": new_id("mcp"),
        "name": clean_name,
        "url": clean_url,
        "transport": transport,
        "tools": clean_tools,
        "allowlist": clean_allow,
        "auth_masked": tokens.mask_token(auth_token) if auth_token else None,
        "auth_encrypted": tokens.encrypt(auth_token, key_material) if auth_token else None,
        "created_at": datetime.now(UTC).isoformat(),
    }
    with store.lock:
        store.put_doc(MCP_SERVER, body["server_id"], body)
    return _view(body)


def delete_server(store, server_id: str) -> bool:
    with store.lock:
        if store.delete_doc(MCP_SERVER, server_id):
            return True
    raise MCPError(404, "not_found", f"MCP 서버 없음: {server_id}")


def validate_rpc_response(data: Any, rpc_id: str) -> dict[str, Any]:
    """JSON-RPC 2.0 응답 엄격 검사: 버전·같은 id·result/error 중 정확히 하나·result는 객체."""
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
        raise MCPError(
            502, "mcp_bad_response", "MCP 응답 형식이 올바르지 않아요 (jsonrpc 2.0 아님)"
        )
    if data.get("id") != rpc_id:
        raise MCPError(502, "mcp_bad_response", "MCP 응답 id가 요청과 달라요")
    has_result, has_error = "result" in data, "error" in data
    if has_result == has_error:
        raise MCPError(502, "mcp_bad_response", "MCP 응답에 result와 error 중 하나만 있어야 해요")
    if has_error:
        raise MCPError(502, "mcp_call_failed", "MCP 서버가 오류를 돌려줬어요")
    if not isinstance(data["result"], dict):
        raise MCPError(502, "mcp_bad_response", "MCP result가 객체가 아니에요")
    return data["result"]


def _check_tool(server: dict[str, Any], tool_name: str) -> dict[str, Any]:
    tools = {str(t.get("name")): t for t in server.get("tools") or []}
    if tool_name not in tools:
        raise MCPError(403, "unknown_tool", f"서버에 없는 도구예요: {tool_name}", tool=tool_name)
    tool = tools[tool_name]
    reason = blocked_reason(tool_name, tool.get("risk"))
    if reason is not None:
        raise MCPError(
            403,
            reason,
            "읽기 전용 도구만 호출할 수 있어요. 위험한 도구는 차단했어요",
            tool=tool_name,
        )
    allowlist = [str(x) for x in server.get("allowlist") or []]
    if tool_name not in allowlist:  # 빈 허용목록이면 모두 차단
        raise MCPError(
            403,
            "not_in_allowlist",
            f"허용목록에 없는 도구예요: {tool_name}",
            tool=tool_name,
        )
    return tool


def call_tool(
    store,
    server_id: str,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    key_material: str,
    timeout_s: float = 10.0,
    max_response_bytes: int = 256 * 1024,
    opener: Any = None,
) -> dict[str, Any]:
    """허용목록·읽기 전용 검증을 통과한 도구만 호출한다."""
    server = get_server(store, server_id)
    _check_tool(server, tool_name)
    if not isinstance(arguments, dict):
        raise MCPError(422, "invalid_arguments", "도구 인자는 객체여야 해요")
    try:
        arg_bytes = json.dumps(arguments, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError) as e:
        raise MCPError(422, "invalid_arguments", "도구 인자가 JSON이 아니에요") from e
    if len(arg_bytes) > MAX_ARGUMENT_BYTES:
        raise MCPError(413, "arguments_too_large", "도구 인자가 너무 커요")

    started = time.monotonic()
    if server.get("transport") == "stub" or str(server.get("url", "")).startswith("stub://"):
        return {
            "server_id": server["server_id"],
            "server_name": server["name"],
            "tool": tool_name,
            "allowed": True,
            "is_error": False,
            "content": [
                {
                    "type": "text",
                    "text": f"[stub:{server['name']}] {tool_name} 결과예요.",
                    "arguments": arguments,
                }
            ],
            "provider": "stub",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }

    validate_server_url(str(server.get("url", "")))  # 규칙이 바뀌기 전에 저장된 주소도 다시 본다
    auth_token = None
    if server.get("auth_encrypted"):
        try:
            auth_token = tokens.decrypt(server["auth_encrypted"], key_material)
        except ValueError as e:
            raise MCPError(409, "reauth_required", "서버 인증 정보를 읽지 못했어요") from e
    rpc_id = new_id("rpc")
    payload = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    req = urllib.request.Request(server["url"], data=payload, headers=headers, method="POST")
    open_fn = opener or _guarded_open
    try:
        with open_fn(req, timeout=timeout_s) as resp:
            raw = resp.read(max_response_bytes + 1)
    except (urllib.error.URLError, TimeoutError) as e:
        raise MCPError(502, "mcp_call_failed", "MCP 서버에 연결하지 못했어요") from e
    if len(raw) > max_response_bytes:
        raise MCPError(502, "mcp_response_too_large", "MCP 서버 응답이 너무 커요")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise MCPError(502, "mcp_call_failed", "MCP 서버 응답을 읽지 못했어요") from e
    result = validate_rpc_response(data, rpc_id)
    content = result.get("content")
    if not isinstance(content, list):
        content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False)[:4000]}]
    return {
        "server_id": server["server_id"],
        "server_name": server["name"],
        "tool": tool_name,
        "allowed": True,
        "is_error": bool(result.get("isError")),
        "content": content,
        "provider": server.get("transport", "http"),
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }


def _rpc(
    url: str,
    method: str,
    params: dict,
    *,
    auth_token: str | None,
    opener,
    timeout_s: float,
    max_response_bytes: int,
    session_id: str | None = None,
) -> tuple[dict, str | None]:
    rpc_id = new_id("rpc")
    body = json.dumps({"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with (opener or _guarded_open)(req, timeout=timeout_s) as resp:
            raw = resp.read(max_response_bytes + 1)
            sid = resp.headers.get("Mcp-Session-Id") if getattr(resp, "headers", None) else None
    except (urllib.error.URLError, TimeoutError) as e:
        raise MCPError(502, "mcp_call_failed", "MCP 서버에 연결하지 못했어요") from e
    if len(raw) > max_response_bytes:
        raise MCPError(502, "mcp_response_too_large", "MCP 서버 응답이 너무 커요")
    text = raw.decode("utf-8", "replace")
    if text.lstrip().startswith(("event:", "data:")):  # Streamable HTTP의 SSE 한 덩어리
        datas = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = datas[-1] if datas else ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise MCPError(502, "mcp_bad_response", "MCP 응답을 읽지 못했어요") from e
    return validate_rpc_response(data, rpc_id), sid


def discover_tools(
    url: str,
    *,
    auth_token: str | None = None,
    opener: Any = None,
    timeout_s: float = 10.0,
    max_response_bytes: int = 256_000,
) -> dict[str, Any]:
    """initialize → tools/list (HTTP JSON 또는 Streamable HTTP 단일 응답). 등록하지 않고 미리보기만.

    도구별 risk는 annotations에서만 정한다(readOnlyHint=true → read, destructiveHint=true → write).
    설명·이름은 신뢰할 수 없는 서버 입력이라 표시용으로만 쓰고 실행 판단에 쓰지 않는다.
    """
    transport, clean = validate_server_url(url)
    if transport == "stub":
        raise MCPError(422, "invalid_server_url", "stub 주소는 탐색할 수 없어요")
    common = dict(
        auth_token=auth_token,
        opener=opener,
        timeout_s=timeout_s,
        max_response_bytes=max_response_bytes,
    )
    init, sid = _rpc(
        clean,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "teddon", "version": "1.5"},
        },
        **common,
    )
    listed, _ = _rpc(clean, "tools/list", {}, session_id=sid, **common)
    tools = []
    for t in (listed.get("tools") or [])[:100]:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            continue
        ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
        risk = (
            "write"
            if ann.get("destructiveHint") is True
            else ("read" if ann.get("readOnlyHint") is True else None)
        )
        tools.append(
            {
                "name": t["name"][:128],
                "description": str(t.get("description") or "")[:500],
                "risk": risk,
                "read_only": is_read_only(t["name"], risk),
            }
        )
    return {
        "protocol_version": init.get("protocolVersion"),
        "server_info": init.get("serverInfo") if isinstance(init.get("serverInfo"), dict) else None,
        "tools": tools,
    }
