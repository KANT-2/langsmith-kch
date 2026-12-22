"""외부 데이터 연결 (Wave 4 / 08) 요청·응답 모양.

- Google Workspace (gmail.readonly · calendar.readonly · drive.readonly)
- Gmail → 공지 수집, Calendar → 기한 읽기, Drive → 문서/OCR 등록
- MCP 서버 등록·도구 호출 (허용목록·읽기 전용 검증)

응답에는 토큰 원문을 절대 넣지 않는다 (마스킹된 값만).
"""

from typing import Any, Literal

from pydantic import AwareDatetime, Field

from .common import Schema

# community: 업체 도메인이지만 DKIM 정렬이 확인되지 않은 메일 (공식 아님 → HOLD 쪽)
SourceTrust = Literal["official", "sms", "community"]
MCPTransport = Literal["http", "stub"]
MCPRisk = Literal["read", "write", "destructive"]


class ConnectorStatus(Schema):
    provider: str
    connected: bool
    scopes: list[str] = Field(default_factory=list)
    connected_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    token_masked: str | None = None  # 예: "ya29…9f2c" (원문 아님)
    has_refresh_token: bool = False
    needs_reauth: bool = False
    reauth_reason: str | None = None
    capabilities: list[str] = Field(default_factory=list)


class ConnectorStatusList(Schema):
    connectors: list[ConnectorStatus]
    oauth_mode: str  # "google" | "stub"
    mcp_servers: int = Field(ge=0)


class GmailSyncRequest(Schema):
    pass_id: str | None = Field(
        default=None, max_length=120
    )  # 비우면 메일 본문으로 이용권을 찾는다
    query: str | None = Field(default=None, max_length=200)
    max_messages: int = Field(default=20, ge=1, le=50)


class NoticeCandidate(Schema):
    message_id: str
    subject: str
    sender: str
    received_at: AwareDatetime | None = None
    source_trust: SourceTrust
    status: Literal["created", "duplicate", "ignored", "unmatched"]
    reason: str | None = None
    pass_id: str | None = None
    notice_id: str | None = None
    case_id: str | None = None
    decision: str | None = None
    notice_type: str | None = None


class GmailSyncResponse(Schema):
    provider: str
    checked: int = Field(ge=0)
    created: int = Field(ge=0)
    duplicates: int = Field(ge=0)
    ignored: int = Field(ge=0)
    unmatched: int = Field(ge=0)
    candidates: list[NoticeCandidate] = Field(default_factory=list)


class CalendarEvent(Schema):
    event_id: str
    title: str
    start: str  # ISO 날짜(종일) 또는 시간대 포함 ISO 시각
    end: str | None = None
    all_day: bool = False
    source: Literal["google_calendar", "pass", "loan"]
    kind: str = "event"  # event · pass_expiry · loan_due
    description: str | None = None
    location: str | None = None
    pass_id: str | None = None
    loan_id: str | None = None


class CalendarEventsResponse(Schema):
    provider: str
    time_min: AwareDatetime
    time_max: AwareDatetime
    events: list[CalendarEvent] = Field(default_factory=list)
    deadlines: list[CalendarEvent] = Field(default_factory=list)
    count: int = Field(ge=0)


class DriveFile(Schema):
    file_id: str
    name: str
    mime_type: str
    modified_at: str | None = None
    size_bytes: int | None = None


class DriveFileList(Schema):
    provider: str
    files: list[DriveFile]


class DriveImportRequest(Schema):
    file_id: str | None = Field(default=None, max_length=200)
    pass_id: str | None = Field(default=None, max_length=120)


class MCPToolAnnotations(Schema):
    """MCP tools/list의 annotations 중 안전 판단에 쓰는 것만 (가산 필드)."""

    readOnlyHint: bool | None = None  # noqa: N815 — MCP 명세 필드 이름
    destructiveHint: bool | None = None  # noqa: N815


class MCPToolSpec(Schema):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=500)
    risk: MCPRisk | None = None
    annotations: MCPToolAnnotations | None = None
    input_schema: dict[str, Any] | None = None  # MCP inputSchema (호출 인자 검증에만 사용)


class MCPServerCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=1, max_length=500)
    transport: MCPTransport = "http"
    tools: list[MCPToolSpec] = Field(default_factory=list, max_length=100)
    allowlist: list[str] | None = Field(default=None, max_length=100)
    auth_token: str | None = Field(default=None, max_length=4096)
    protocol_version: str | None = Field(default=None, max_length=32)


class MCPServerUpdate(Schema):
    """MCP 서버 수정. 보낸 필드만 바꾼다. auth_token을 지우려면 clear_auth=true."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    url: str | None = Field(default=None, min_length=1, max_length=500)
    transport: MCPTransport | None = None
    tools: list[MCPToolSpec] | None = Field(default=None, max_length=100)
    allowlist: list[str] | None = Field(default=None, max_length=100)
    auth_token: str | None = Field(default=None, max_length=4096)
    clear_auth: bool = False
    protocol_version: str | None = Field(default=None, max_length=32)


class MCPToolView(Schema):
    name: str
    description: str = ""
    risk: str | None = None
    read_only: bool
    allowed: bool
    reason: str | None = None
    input_schema: dict[str, Any] | None = None
    required_fields: list[str] = Field(default_factory=list)


class MCPServerView(Schema):
    server_id: str
    name: str
    url: str
    transport: str
    tools: list[MCPToolView] = Field(default_factory=list)
    allowlist: list[str] = Field(default_factory=list)
    auth_masked: str | None = None
    protocol_version: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime | None = None


class MCPServerList(Schema):
    servers: list[MCPServerView] = Field(default_factory=list)


class MCPToolCallRequest(Schema):
    tool: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


class MCPToolCallResult(Schema):
    server_id: str
    server_name: str
    tool: str
    allowed: bool
    is_error: bool
    content: list[dict[str, Any]] = Field(default_factory=list)
    provider: str
    elapsed_ms: int = Field(ge=0)
    audit_id: str | None = None
