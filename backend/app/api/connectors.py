"""외부 데이터 연결 API (Wave 4 / 08).

Google Workspace (gmail.readonly · calendar.readonly · drive.readonly):
  GET    /api/connectors/status
  GET    /api/connectors/google/connect | callback
  DELETE /api/connectors/{provider}
  POST   /api/connectors/gmail/sync        메일 → 공지 파이프라인
  GET    /api/connectors/calendar/events   향후 일정 + 이용권·차용 기한
  GET    /api/connectors/drive/files
  POST   /api/connectors/drive/import      Drive PDF·이미지 → passes/intake 초안
MCP 클라이언트:
  POST/GET /api/connectors/mcp/servers, DELETE /api/connectors/mcp/servers/{id}
  POST     /api/connectors/mcp/{id}/call   허용목록·읽기 전용 검증 뒤 호출

토큰은 세션(사용자) 저장소에 암호화해 저장하고 응답에는 마스킹 값만 보여 준다.
"""

import secrets

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.auth import split_state_cookie
from app.auth import new_pkce_pair
from app.config import get_settings
from app.connectors import calendar as calendar_conn
from app.connectors import drive as drive_conn
from app.connectors import gmail as gmail_conn
from app.connectors import mcp, tokens
from app.connectors.google import (
    CAPABILITIES,
    CAPABILITY_SCOPES,
    WorkspaceError,
    make_workspace_provider,
)
from app.passes import ocr
from app.schemas import (
    CalendarEventsResponse,
    ConnectorStatus,
    ConnectorStatusList,
    DriveFileList,
    DriveImportRequest,
    GmailSyncRequest,
    GmailSyncResponse,
    MCPServerCreate,
    MCPServerList,
    MCPServerView,
    MCPToolCallRequest,
    MCPToolCallResult,
)

from .deps import Store

router = APIRouter(prefix="/api", tags=["connectors"])

STATE_COOKIE = "kch_connector_state"
PROVIDERS = ("google",)


def _err(status: int, code: str, detail: str, **extra):
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


def _base_url(request: Request) -> str:
    s = get_settings()
    return (s.app_base_url or str(request.base_url)).rstrip("/")


def _callback_url(request: Request) -> str:
    return f"{_base_url(request)}/api/connectors/google/callback"


def _workspace(request: Request):
    return getattr(request.app.state, "workspace_provider", None) or make_workspace_provider(
        get_settings()
    )


def _set_state_cookie(response, state: str) -> None:
    s = get_settings()
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
        path="/",
    )


def _clear_state_cookie(response) -> None:
    s = get_settings()
    response.delete_cookie(
        STATE_COOKIE,
        path="/",
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
    )


def _access_token(request: Request, store):
    """(provider, access_token, error_response). 연결 전이면 409 not_connected."""
    settings = get_settings()
    ws = _workspace(request)
    key = tokens.connector_key(settings)
    bundle = tokens.load_token(store, "google", key)
    if bundle is None:
        return (
            ws,
            None,
            _err(
                409,
                "not_connected",
                "먼저 Google 연결을 해 주세요 (/api/connectors/google/connect)",
            ),
        )
    if tokens.expires_soon(bundle):
        if not bundle.refresh_token:
            return ws, None, _err(409, "reauth_required", "연결이 만료됐어요. 다시 연결해 주세요")
        try:
            fresh = ws.refresh(bundle.refresh_token)
        except (WorkspaceError, NotImplementedError):
            return (
                ws,
                None,
                _err(409, "reauth_required", "연결을 갱신하지 못했어요. 다시 연결해 주세요"),
            )
        fresh.connected_at = bundle.connected_at or fresh.connected_at
        tokens.save_token(store, "google", fresh, key)
        bundle = fresh
    return ws, bundle.access_token, None


@router.get("/connectors/status", response_model=ConnectorStatusList)
def connectors_status(request: Request, store: Store):
    st = tokens.token_status(store, "google")
    connected = bool(st.get("connected"))
    return ConnectorStatusList(
        connectors=[
            ConnectorStatus(
                provider="google",
                connected=connected,
                scopes=st.get("scopes") or [],
                connected_at=st.get("connected_at"),
                expires_at=st.get("expires_at"),
                token_masked=st.get("token_masked"),
                has_refresh_token=bool(st.get("has_refresh_token")),
                needs_reauth=bool(st.get("needs_reauth")),
                capabilities=list(CAPABILITIES) if connected else [],
            )
        ],
        oauth_mode=_workspace(request).mode,
        mcp_servers=len(store.list_docs(mcp.MCP_SERVER)),
    )


@router.get("/connectors/google/connect")
def google_connect(
    request: Request,
    store: Store,
    capability: str | None = Query(default=None, pattern="^(gmail|calendar|drive)$"),
):
    """Google 동의 화면(키가 없으면 stub 콜백)으로 보낸다. state·PKCE는 HttpOnly 쿠키에 둔다.

    capability를 주면 그 기능의 읽기 전용 범위만 요청한다(기능별 동의).
    """
    ws = _workspace(request)
    if not getattr(ws, "configured", True):
        return _err(503, "oauth_not_configured", "Google 연결 설정이 아직 없어요")
    state = secrets.token_urlsafe(24)
    verifier, challenge = new_pkce_pair()
    scopes = (CAPABILITY_SCOPES[capability],) if capability else None
    url = ws.authorization_url(state, _callback_url(request), challenge, scopes=scopes)
    response = RedirectResponse(url, status_code=302)
    _set_state_cookie(response, f"{state}.{verifier}")
    return response


@router.get("/connectors/google/callback")
def google_callback(request: Request, store: Store):
    """state 확인 → 코드 교환 → 사용자별 토큰 암호화 저장 → 성공 주소로 이동."""
    settings = get_settings()
    q = request.query_params
    if err := q.get("error"):
        return _err(400, "oauth_denied", f"연결이 취소됐거나 거부됐어요: {err}")
    state = q.get("state") or ""
    cookie_state, verifier = split_state_cookie(request.cookies.get(STATE_COOKIE) or "")
    if (
        not state
        or not cookie_state
        or not verifier
        or not secrets.compare_digest(state, cookie_state)
    ):
        return _err(400, "invalid_state", "연결 요청이 만료됐거나 올바르지 않아요")
    code = q.get("code")
    if not code:
        return _err(400, "missing_code", "인가 코드가 없어요")
    ws = _workspace(request)
    if not getattr(ws, "configured", True):
        return _err(503, "oauth_not_configured", "Google 연결 설정이 아직 없어요")
    try:
        bundle = ws.exchange_code(code, _callback_url(request), verifier)
    except WorkspaceError as e:
        return _err(e.status, e.code, str(e))
    tokens.save_token(store, "google", bundle, tokens.connector_key(settings))
    target = settings.connector_success_redirect or f"{_base_url(request)}/api/connectors/status"
    response = RedirectResponse(target, status_code=302)
    _clear_state_cookie(response)
    return response


@router.delete("/connectors/{provider}")
def disconnect(provider: str, store: Store):
    if provider not in PROVIDERS:
        return _err(404, "unknown_provider", f"지원하지 않는 연결이에요: {provider}")
    if not tokens.delete_token(store, provider):
        return _err(404, "not_connected", "연결되어 있지 않아요")
    return {"provider": provider, "disconnected": True}


@router.post("/connectors/gmail/sync", response_model=GmailSyncResponse)
async def gmail_sync(request: Request, store: Store, body: GmailSyncRequest | None = None):
    """메일에서 공지 후보를 골라 공지 파이프라인(notice_graph)에 넣는다."""
    body = body or GmailSyncRequest()
    settings = get_settings()
    ws, token, err = _access_token(request, store)
    if err is not None:
        return err
    if body.pass_id is not None and store.get_pass(body.pass_id) is None:
        return _err(404, "not_found", f"이용권 없음: {body.pass_id}")
    deps = {
        "classifier": getattr(request.app.state, "classifier", None),
        "writer": getattr(request.app.state, "writer", None),
        "evidence": getattr(request.app.state, "evidence", None),
        "personal_model": getattr(request.app.state, "personal_model", None),
    }
    try:
        return await gmail_conn.sync_gmail(
            store,
            ws,
            token,
            pass_id=body.pass_id,
            query=body.query,
            max_messages=min(body.max_messages, settings.gmail_sync_max_messages),
            deps=deps,
        )
    except WorkspaceError as e:
        return _err(e.status, e.code, str(e))


@router.get("/connectors/calendar/events", response_model=CalendarEventsResponse)
def calendar_events(
    request: Request,
    store: Store,
    days: int = Query(default=14, ge=1, le=365),
    include_internal: bool = True,
):
    """향후 days일의 캘린더 일정과 이용권 만료·차용 상환 기한."""
    ws, token, err = _access_token(request, store)
    if err is not None:
        return err
    try:
        return calendar_conn.upcoming(
            store, ws, token, days=days, include_internal=include_internal
        )
    except WorkspaceError as e:
        return _err(e.status, e.code, str(e))


@router.get("/connectors/drive/files", response_model=DriveFileList)
def drive_files(request: Request, store: Store):
    ws, token, err = _access_token(request, store)
    if err is not None:
        return err
    try:
        files = ws.list_drive_files(token, max_results=20)
    except WorkspaceError as e:
        return _err(e.status, e.code, str(e))
    return DriveFileList(provider=ws.name, files=files)


@router.post("/connectors/drive/import", status_code=201)
def drive_import(request: Request, store: Store, body: DriveImportRequest | None = None):
    """Drive의 PDF·이미지를 내려받아 Wave 1 passes/intake 초안으로 등록한다."""
    body = body or DriveImportRequest()
    settings = get_settings()
    ws, token, err = _access_token(request, store)
    if err is not None:
        return err
    if body.pass_id is not None and store.get_pass(body.pass_id) is None:
        return _err(404, "not_found", f"이용권 없음: {body.pass_id}")
    parser = getattr(request.app.state, "pass_parser", None) or ocr.make_parser(settings)
    max_bytes = int(getattr(request.app.state, "max_upload_bytes", settings.max_upload_bytes))
    try:
        return drive_conn.import_file(
            store,
            ws,
            token,
            file_id=body.file_id,
            max_bytes=max_bytes,
            parser=parser,
            pass_id=body.pass_id,
        )
    except WorkspaceError as e:
        return _err(e.status, e.code, str(e))
    except ocr.UploadRejected as e:
        return _err(e.status, e.code, e.detail)


# ---------------- MCP 클라이언트 ----------------


@router.post("/connectors/mcp/discover")
def mcp_discover(request: Request, body: dict):
    """등록 전 미리보기: initialize·tools/list. 위험 판단은 annotations로만, 저장하지 않는다."""
    url = str(body.get("url") or "")
    token = body.get("auth_token")
    try:
        return mcp.discover_tools(
            url,
            auth_token=str(token) if token else None,
            opener=getattr(request.app.state, "mcp_opener", None),
        )
    except mcp.MCPError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/connectors/mcp/servers", response_model=MCPServerView, status_code=201)
def mcp_create(body: MCPServerCreate, store: Store):
    settings = get_settings()
    try:
        return mcp.create_server(
            store,
            name=body.name,
            url=body.url,
            transport=body.transport,
            tools=[t.model_dump() for t in body.tools],
            allowlist=body.allowlist,
            auth_token=body.auth_token,
            key_material=tokens.connector_key(settings),
            max_servers=settings.mcp_max_servers,
        )
    except mcp.MCPError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.get("/connectors/mcp/servers", response_model=MCPServerList)
def mcp_list(store: Store):
    return MCPServerList(servers=mcp.list_servers(store))


@router.delete("/connectors/mcp/servers/{server_id}")
def mcp_delete(server_id: str, store: Store):
    try:
        mcp.delete_server(store, server_id)
    except mcp.MCPError as e:
        return _err(e.status, e.code, e.detail, **e.extra)
    return {"server_id": server_id, "deleted": True}


@router.post("/connectors/mcp/{server_id}/call", response_model=MCPToolCallResult)
def mcp_call(server_id: str, body: MCPToolCallRequest, request: Request, store: Store):
    settings = get_settings()
    try:
        return mcp.call_tool(
            store,
            server_id,
            tool_name=body.tool,
            arguments=body.arguments,
            key_material=tokens.connector_key(settings),
            timeout_s=settings.mcp_timeout_s,
            max_response_bytes=settings.mcp_max_response_bytes,
            opener=getattr(request.app.state, "mcp_opener", None),
        )
    except mcp.MCPError as e:
        return _err(e.status, e.code, e.detail, **e.extra)
