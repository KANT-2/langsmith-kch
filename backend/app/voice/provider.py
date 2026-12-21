"""음성 STT·TTS provider 어댑터 (Wave 4 / 07).

- ``STTProvider`` / ``TTSProvider``: 갈아 끼울 수 있는 인터페이스
- ``OpenAIVoiceProvider``: OPENAI_API_KEY가 있을 때 OpenAI 오디오 API를 쓴다
  (전사: /v1/audio/transcriptions, 합성: /v1/audio/speech). 실패하면 stub으로 내려간다
- ``StubVoiceProvider``: 키가 없거나 로컬·테스트용. 외부 패키지 없이 표준 라이브러리만 쓴다.
  업로드 바이트에 ``STUBTEXT:<문장>``이 있으면 그 문장을 전사 결과로 돌려주고,
  TTS는 짧은 무음 WAV를 만든다
"""

from __future__ import annotations

import json
import re
import secrets
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.voice import audio

STUB_TEXT_MARKER = re.compile(r"STUBTEXT:([^\x00\r\n]+)")
DEFAULT_STUB_TRANSCRIPT = "안녕하세요"


@dataclass
class TranscriptionResult:
    transcript: str
    duration_s: float
    provider: str
    language: str | None = None
    warning: str | None = None


@dataclass
class SpeechResult:
    audio: bytes
    content_type: str
    provider: str
    duration_s: float = 0.0
    warning: str | None = None


class STTProvider(ABC):
    name = "stt"

    @abstractmethod
    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult: ...


class TTSProvider(ABC):
    name = "tts"

    @abstractmethod
    def synthesize(self, text: str, *, voice: str | None = None) -> SpeechResult: ...


class StubVoiceProvider(STTProvider, TTSProvider):
    """로컬·테스트용 STT·TTS. 네트워크를 쓰지 않고 결정적이다."""

    name = "stub"

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        text = data.decode("utf-8", errors="ignore")
        hit = STUB_TEXT_MARKER.search(text)
        transcript = hit.group(1).strip() if hit else DEFAULT_STUB_TRANSCRIPT
        fmt = family or audio.sniff_family(data) or "wav"
        duration = audio.estimate_duration_s(data, fmt, transcript)
        return TranscriptionResult(
            transcript=transcript,
            duration_s=duration,
            provider=self.name,
            language=language or "ko",
        )

    def synthesize(self, text: str, *, voice: str | None = None) -> SpeechResult:
        spoken = (text or "").strip()
        duration = round(min(max(len(spoken) * 0.06, 0.1), 3.0), 2)
        return SpeechResult(
            audio=audio.make_silence_wav(duration),
            content_type="audio/wav",
            provider=self.name,
            duration_s=duration,
        )


class OpenAIVoiceProvider(STTProvider, TTSProvider):
    """OpenAI 오디오 API. 호출이 실패하면 StubVoiceProvider로 대체한다."""

    name = "openai"
    stt_endpoint = "https://api.openai.com/v1/audio/transcriptions"
    tts_endpoint = "https://api.openai.com/v1/audio/speech"

    def __init__(
        self,
        api_key: str,
        *,
        stt_model: str = "gpt-4o-mini-transcribe",
        tts_model: str = "gpt-4o-mini-tts",
        voice: str = "alloy",
        timeout_s: float = 60.0,
        opener: Any = None,
        fallback: StubVoiceProvider | None = None,
    ) -> None:
        self.api_key = api_key
        self.stt_model = stt_model
        self.tts_model = tts_model
        self.voice = voice
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen
        self.fallback = fallback or StubVoiceProvider()

    @staticmethod
    def _safe_filename(filename: str) -> str:
        cleaned = re.sub(r'[\r\n"\\]', "_", filename or "audio.wav").strip()
        return cleaned[:120] or "audio.wav"

    def _transcribe_openai(
        self, data: bytes, content_type: str, filename: str, language: str | None
    ) -> str:
        boundary = f"----kchvoice{secrets.token_hex(8)}"
        parts: list[bytes] = []
        safe_name = self._safe_filename(filename)
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode()
            + data
            + b"\r\n"
        )
        fields = [("model", self.stt_model), ("response_format", "json")]
        if language:
            fields.append(("language", language))
        for key, value in fields:
            parts.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                ).encode()
            )
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            self.stt_endpoint,
            data=b"".join(parts),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
        )
        with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
            payload = json.loads(resp.read().decode("utf-8"))
        text = payload.get("text")
        if not isinstance(text, str):
            raise ValueError("transcript missing")
        return text.strip()

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        fmt = family or audio.sniff_family(data) or "wav"
        try:
            text = self._transcribe_openai(data, content_type, filename, language)
            return TranscriptionResult(
                transcript=text,
                duration_s=audio.estimate_duration_s(data, fmt, text),
                provider=self.name,
                language=language,
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            KeyError,
            ValueError,
            json.JSONDecodeError,
        ) as e:
            fb = self.fallback.transcribe(
                data, content_type, filename, family=fmt, language=language
            )
            return TranscriptionResult(
                transcript=fb.transcript,
                duration_s=fb.duration_s,
                provider=fb.provider,
                language=fb.language,
                warning=f"OpenAI STT 호출 실패({type(e).__name__}) — 스텁으로 대체",
            )

    def synthesize(self, text: str, *, voice: str | None = None) -> SpeechResult:
        body = json.dumps(
            {
                "model": self.tts_model,
                "voice": voice or self.voice,
                "input": (text or "")[:4096],
                "response_format": "mp3",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.tts_endpoint,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                data = resp.read()
            if not data:
                raise ValueError("empty audio")
            return SpeechResult(
                audio=data,
                content_type="audio/mpeg",
                provider=self.name,
                duration_s=audio.estimate_duration_s(data, "mp3", text),
            )
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            fb = self.fallback.synthesize(text, voice=voice)
            return SpeechResult(
                audio=fb.audio,
                content_type=fb.content_type,
                provider=fb.provider,
                duration_s=fb.duration_s,
                warning=f"OpenAI TTS 호출 실패({type(e).__name__}) — 스텁으로 대체",
            )


def make_voice_provider(settings: Any) -> STTProvider & TTSProvider:
    """OPENAI_API_KEY가 있으면 OpenAI, 없으면 stub."""
    key = getattr(settings, "openai_api_key", "") or ""
    if key:
        return OpenAIVoiceProvider(
            key,
            stt_model=getattr(settings, "voice_stt_model", "gpt-4o-mini-transcribe"),
            tts_model=getattr(settings, "voice_tts_model", "gpt-4o-mini-tts"),
            voice=getattr(settings, "voice_tts_voice", "alloy"),
            timeout_s=float(getattr(settings, "voice_timeout_s", 60.0)),
        )
    return StubVoiceProvider()
