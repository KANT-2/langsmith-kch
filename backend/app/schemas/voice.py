"""음성 에이전트 (Wave 4 / 07) 요청·응답 모양.

- VoiceTranscription: POST /api/voice/transcribe 결과
- VoiceBriefingRequest/Response: POST /api/voice/briefing (브리핑 대본 + TTS)
- AgentChatRequest/Response: POST /api/agent/chat (읽기 도구 호출 + 확인 카드)
"""

from typing import Any, Literal

from pydantic import AwareDatetime, Field

from .common import Schema

Channel = Literal["text", "voice"]
Scope = Literal["today", "week"]
Focus = Literal["full", "notifications"]
ResponseFormat = Literal["json", "audio"]
BlockedReason = Literal["external_send_blocked", "payment_blocked"]


class VoiceTranscription(Schema):
    """음성 업로드 → 텍스트 변환 결과."""

    transcript: str
    duration_s: float = Field(ge=0)
    provider: str
    filename: str
    content_type: str
    size_bytes: int = Field(ge=0)
    format: str  # wav · mp3 · m4a · webm · ogg (검증한 실제 형식)
    language: str | None = None
    warning: str | None = None


class VoiceBriefingRequest(Schema):
    scope: Scope = "today"
    focus: Focus = "full"
    voice: str | None = Field(default=None, max_length=40)  # 목록(VOICE_CATALOG)에 있는 값만
    style: str | None = Field(default=None, max_length=20)  # preferences.STYLES 키만
    privacy: Literal["summary", "full"] | None = None  # 없으면 사용자 설정
    include_audio: bool = True
    response_format: ResponseFormat = "json"
    # 직접 만든 대본·알림 요약을 읽어 주고 싶을 때 (있으면 브리핑 대신 이 문장을 읽는다)
    script: str | None = Field(default=None, min_length=1, max_length=4000)


class VoiceBriefingResponse(Schema):
    scope: Scope
    focus: Focus
    script: str
    provider: str
    audio_content_type: str | None = None
    audio_base64: str | None = None
    audio_size_bytes: int = Field(default=0, ge=0)
    item_count: int = Field(default=0, ge=0)
    generated_at: AwareDatetime
    warning: str | None = None


class AgentChatRequest(Schema):
    message: str = Field(min_length=1, max_length=2000)
    channel: Channel = "text"
    pass_id: str | None = Field(default=None, max_length=120)


class AgentToolCall(Schema):
    """이번 질의에서 실제로 호출한 읽기 도구 기록."""

    tool: str  # passes · cases · notifications · loans
    arguments: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    count: int | None = None


class PendingConfirmation(Schema):
    """실행·변경 전에 사용자 확인을 받는 카드. 이 응답에서는 아무것도 실행하지 않는다."""

    confirmation_id: str
    action: str
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool = True
    status: Literal["pending"] = "pending"
    created_at: AwareDatetime
    expires_at: AwareDatetime


class BlockedAction(Schema):
    """외부 발송·결제처럼 이 경로에서 실행하면 안 되는 요청."""

    reason: BlockedReason
    detail: str


class ChatBudget(Schema):
    requests_used: int = Field(ge=0)
    requests_limit: int = Field(ge=0)
    tokens_used: int = Field(ge=0)
    tokens_limit: int = Field(ge=0)


class AgentChatResponse(Schema):
    reply: str
    intent: str
    channel: Channel = "text"
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    pending_confirmation: PendingConfirmation | None = None
    blocked: BlockedAction | None = None
    budget: ChatBudget
