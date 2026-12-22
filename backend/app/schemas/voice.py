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
GoalStatus = Literal[
    "replan_needed",
    "running",
    "waiting_external",
    "waiting_approval",
    "partial",
    "on_hold",
    "retrying",
    "paused",
    "completed",
    "cancelled",
]


class VoiceBriefingItem(Schema):
    """브리핑 대본을 만든 근거 항목 하나 (알림·이용권 만료·차용 기한)."""

    kind: Literal["notification", "pass_expiry", "loan_due"]
    title: str
    detail: str = ""
    when: str = ""


class ChatBriefingSummary(Schema):
    """채팅·음성 질의로 브리핑을 요청했을 때의 응답 요약 (오디오는 /api/voice/briefing)."""

    scope: Scope = "today"
    focus: Focus = "full"
    script: str
    item_count: int = Field(default=0, ge=0)
    items: list[VoiceBriefingItem] = Field(default_factory=list)
    goal_count: int = Field(default=0, ge=0)


class VoiceGoalSummary(Schema):
    """음성/채팅으로 '맡긴 일(목표)'을 조회할 때 돌려주는 요약 계약."""

    goal_id: str
    source: Literal["case_goal", "loan_goal"]
    title: str
    status: str
    progress_done: int = Field(default=0, ge=0)
    progress_total: int = Field(default=0, ge=0)
    current_step: str | None = None
    next_check_on: str | None = None
    needs_approval: bool = False
    updated_at: str | None = None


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
    # 서버 VAD 게이트가 판단했을 때만 채운다. 무음이면 stt를 부르지 않고 transcript=""로 돌려준다
    vad: "VoiceVadCheck | None" = None


class VoiceVadCheck(Schema):
    """POST /api/voice/transcribe의 서버 VAD 게이트 기록 (Silero 우선 · 음량 VAD 폴백)."""

    checked: bool = True
    speech: bool
    reason: str  # speech_detected | no_speech
    backend: str  # silero_vad | energy_rms
    probability: float | None = None
    frames: int = Field(default=0, ge=0)
    speech_ms: int = Field(default=0, ge=0)
    skipped_stt: bool = False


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
    contract_version: Literal["voice-briefing-v1"] = "voice-briefing-v1"
    scope: Scope
    focus: Focus
    script: str
    provider: str
    audio_content_type: str | None = None
    audio_base64: str | None = None
    audio_size_bytes: int = Field(default=0, ge=0)
    item_count: int = Field(default=0, ge=0)
    items: list[VoiceBriefingItem] = Field(default_factory=list)
    goal_count: int = Field(default=0, ge=0)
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


class ChatLlmInfo(Schema):
    """음성·텍스트 대화 응답에 GPT-6 Luna를 썼는지(또는 왜 규칙 응답으로 내려갔는지) 기록.

    ``used``가 True면 ``reply``가 Luna 답변이다. False면 ``reply``는 기존 규칙 응답이다.
    """

    used: bool = False
    fallback: bool = False
    reason: str = "disabled"
    model: str = ""
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    attempts: int = Field(default=0, ge=0)
    traced: bool = False
    repeat_guard: bool = False
    unsafe_claim: bool = False


class AgentChatResponse(Schema):
    """음성·채팅 질의 1건의 응답 계약.

    - 읽기 의도(passes·cases·notifications·loans·goals·briefing·overview)만 도구를 부른다
    - 변경은 ``pending_confirmation`` 카드, 외부 발송·결제는 ``blocked``
    - 서버는 턴 상태를 저장하지 않는다(``stateless``) — 끊기면 같은 요청을 다시 보내면 된다
    """

    contract_version: Literal["voice-chat-v1"] = "voice-chat-v1"
    reply: str
    intent: str
    channel: Channel = "text"
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    goals: list[VoiceGoalSummary] = Field(default_factory=list)
    briefing: ChatBriefingSummary | None = None
    pending_confirmation: PendingConfirmation | None = None
    blocked: BlockedAction | None = None
    llm: ChatLlmInfo | None = None
    budget: ChatBudget
