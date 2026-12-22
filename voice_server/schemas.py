"""voice_server 요청·응답 모델 (Pydantic v2, extra=forbid)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    profile: str | None = Field(default=None, max_length=32)  # calm · warm · urgent · thinking
    emotion: str | None = Field(
        default=None, max_length=32
    )  # neutral · reassuring · alert · briefing
    style: str | None = Field(
        default=None, max_length=32
    )  # 백엔드 STYLES 키 호환(calm·bright·careful·relief)
    speed: float | None = Field(default=None, ge=0.5, le=1.5)  # 프리셋 속도 덮어쓰기
    tau: float | None = Field(default=None, ge=0.0, le=1.0)  # OpenVoice 톤 강도 덮어쓰기
    voice: str | None = Field(default=None, max_length=40)  # 클라이언트 목소리 이름(로그용)
    reference_voice_id: str | None = Field(default=None, max_length=64)
    openvoice: Literal["auto", "true", "false"] | None = None


class SynthesizeResponse(BaseModel):
    audio_base64: str
    content_type: str
    provider: str
    engine: str
    engine_chain: list[str]
    fallback_chain: list[str]
    voice_profile: dict[str, Any]
    openvoice: dict[str, Any]
    warning: str | None = None
    duration_s: float
    sample_rate: int
    steps: list[dict[str, Any]] = Field(default_factory=list)
    total_ms: float | None = None
    rss_mb: float | None = None
    request_id: str


class TranscribeResponse(BaseModel):
    transcript: str
    duration_s: float
    provider: str
    language: str | None = None
    skipped_stt: bool = False
    vad: dict[str, Any] | None = None
    model: str | None = None
    transcribe_ms: float | None = None
    warning: str | None = None
    request_id: str


class ReferenceVoiceResponse(BaseModel):
    voice_id: str
    stored: bool = True
    consent_confirmed: bool = True
    owner: str
    license: str
    purpose: str
    audio_sha256: str
    size_bytes: int
    sample_rate: int
    duration_s: float
    created_at: str
    request_id: str
