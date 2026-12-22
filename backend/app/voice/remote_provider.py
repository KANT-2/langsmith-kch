"""독립 음성 서버(``voice_server/``)와 백엔드를 잇는 Provider.

- ``RemoteVoiceProvider``: ``VOICE_SERVER_URL``로 ``/v1/transcribe``·``/v1/synthesize``·
  ``/v1/synthesize/stream``을 부른다. ``VOICE_SERVER_TOKEN``은 ``Authorization: Bearer`` 헤더로만
  보내고 URL·본문·로그에 남기지 않는다. 브라우저는 이 주소·토큰을 전혀 모른다(백엔드 환경변수 전용).
- 감정/속도 프리셋: 백엔드 말하기 방식(``preferences.STYLES`` 문장 또는 style 키, 프리셋 이름)을
  ``profiles.py``의 정식 프리셋(calm·warm·urgent·thinking)으로 바꿔 ``profile``로 보낸다.
- ``FallbackChainProvider``: ``auto`` + ``VOICE_SERVER_URL``일 때 **remote → local → stub** 순서.
  유료 OpenAI 음성 API는 체인에 절대 넣지 않는다. remote가 실패하면 local(MeloTTS, 있으면) →
  stub(화면이 브라우저 TTS → 글로 내려가는 표시) 순서로 복구한다.
- 원격 실패는 모두 ``VoiceProviderError``로 바꾼다(가짜 전사·무음으로 성공 표시하지 않음).
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import secrets
import urllib.error
import urllib.request
from typing import Any

from . import profiles as vprofiles
from .provider import (
    SpeechResult,
    STTProvider,
    TranscriptionResult,
    TTSProvider,
    VoiceProviderError,
)

_SAFE_FILENAME = re.compile(r'[\r\n"\\]')


class RemoteVoiceProviderError(VoiceProviderError):
    """원격 음성 서버 오류. ``cause``에 ``voice_server_<status>:<error>`` 형태로 남긴다."""

    def __init__(
        self,
        code: str,
        cause: str,
        *,
        status_code: int | None = None,
        remote_error: str = "",
        detail: str = "",
    ) -> None:
        super().__init__(code, cause)
        self.status_code = status_code
        self.remote_error = remote_error
        self.detail = detail


def _http_error_info(e: urllib.error.HTTPError) -> tuple[str, str]:
    remote_error, detail = "", ""
    try:
        raw = e.read()[:4096]
        payload = json.loads(raw.decode("utf-8", errors="ignore"))
        if isinstance(payload, dict):
            remote_error = str(payload.get("error") or "")[:80]
            detail = str(payload.get("detail") or "")[:200]
    except Exception:  # noqa: BLE001 — 오류 본문이 JSON이 아닐 수 있다
        pass
    cause = f"voice_server_{e.code}" + (f":{remote_error}" if remote_error else "")
    return cause, detail


class RemoteVoiceProvider(STTProvider, TTSProvider):
    name = "remote"

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        timeout_s: float = 60.0,
        profile_default: str = "calm",
        openvoice_enabled: str = "auto",
        opener: Any = None,
    ) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.token = (token or "").strip()
        self.timeout_s = float(timeout_s)
        self.profile_default = (profile_default or "calm").strip().lower()
        self.openvoice_enabled = (openvoice_enabled or "auto").strip().lower()
        self._open = opener or urllib.request.urlopen

    def configured(self) -> bool:
        return bool(self.base_url)

    def available(self) -> dict[str, bool]:
        return {"stt": self.configured(), "tts": self.configured()}

    def _headers(self, content_type: str, accept: str = "application/json") -> dict[str, str]:
        headers = {"Content-Type": content_type, "Accept": accept}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @staticmethod
    def _code(op: str) -> str:
        return "stt_failed" if op == "stt" else "tts_failed"

    def _open_json(self, req: urllib.request.Request, op: str) -> dict[str, Any]:
        code = self._code(op)
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                raw = resp.read()
        except urllib.error.HTTPError as e:
            cause, detail = _http_error_info(e)
            raise RemoteVoiceProviderError(
                code, cause, status_code=e.code, remote_error=cause.split(":")[-1], detail=detail
            ) from e
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            raise RemoteVoiceProviderError(
                code, f"voice_server_unreachable:{type(e).__name__}"
            ) from e
        if not raw:
            raise RemoteVoiceProviderError(code, "voice_server_empty_response")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError as e:
            raise RemoteVoiceProviderError(code, "voice_server_invalid_json") from e
        if not isinstance(payload, dict):
            raise RemoteVoiceProviderError(code, "voice_server_bad_payload")
        return payload

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        if not self.configured():
            raise RemoteVoiceProviderError("stt_failed", "voice_server_url_not_configured")
        boundary = f"----kchvoice{secrets.token_hex(8)}"
        safe_name = _SAFE_FILENAME.sub("_", filename or "audio.wav").strip()[:120] or "audio.wav"
        parts: list[bytes] = [
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
                f"Content-Type: {content_type or 'application/octet-stream'}\r\n\r\n"
            ).encode()
            + data
            + b"\r\n"
        ]
        lang = (language or "ko")[:8]
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\n{lang}\r\n'
            ).encode()
        )
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            f"{self.base_url}/v1/transcribe",
            data=b"".join(parts),
            headers=self._headers(f"multipart/form-data; boundary={boundary}"),
            method="POST",
        )
        payload = self._open_json(req, "stt")
        transcript = payload.get("transcript")
        if not isinstance(transcript, str):
            raise RemoteVoiceProviderError("stt_failed", "voice_server_bad_payload:transcript")
        skipped = bool(payload.get("skipped_stt"))
        return TranscriptionResult(
            transcript="" if skipped else transcript.strip(),
            duration_s=float(payload.get("duration_s") or 0.0),
            provider=self.name,
            language=payload.get("language") or (None if skipped else lang),
            warning=payload.get("warning"),
        )

    def resolve_profile(
        self,
        *,
        voice: str | None = None,
        instructions: str | None = None,
        profile: str | None = None,
    ) -> str:
        """(호출 인자 → 프리셋 정식 키). 모르면 ``VOICE_PROFILE_DEFAULT``."""
        if profile is not None and str(profile).strip():
            key = vprofiles.resolve_key(profile)
            if key is not None:
                return key
        if voice is not None:
            key = vprofiles.resolve_key(voice)
            if key is not None:
                return key
        style = vprofiles.instruction_style(instructions)
        if style is None and voice in vprofiles.STYLE_TO_PROFILE:
            style = voice
        if style is not None:
            return vprofiles.STYLE_TO_PROFILE[style]
        return vprofiles.resolve_key(self.profile_default) or "calm"

    def _synthesize_payload(
        self,
        text: str,
        *,
        voice: str | None,
        instructions: str | None,
        profile: str | None,
        openvoice: str | None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": (text or "")[:4000],
            "profile": self.resolve_profile(
                voice=voice, instructions=instructions, profile=profile
            ),
            "openvoice": (openvoice or self.openvoice_enabled).strip().lower(),
        }
        if voice and len(voice) <= 40:
            payload["voice"] = voice
        return payload

    def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        instructions: str | None = None,
        profile: str | None = None,
        openvoice: str | None = None,
    ) -> SpeechResult:
        if not self.configured():
            raise RemoteVoiceProviderError("tts_failed", "voice_server_url_not_configured")
        body = json.dumps(
            self._synthesize_payload(
                text, voice=voice, instructions=instructions, profile=profile, openvoice=openvoice
            ),
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/synthesize",
            data=body,
            headers=self._headers("application/json"),
            method="POST",
        )
        payload = self._open_json(req, "tts")
        encoded = payload.get("audio_base64")
        if not isinstance(encoded, str) or not encoded:
            raise RemoteVoiceProviderError("tts_failed", "voice_server_bad_payload:audio_base64")
        try:
            audio = base64.b64decode(encoded, validate=True)
        except Exception as e:  # noqa: BLE001
            raise RemoteVoiceProviderError("tts_failed", "voice_server_bad_audio_encoding") from e
        if not audio:
            raise RemoteVoiceProviderError("tts_failed", "voice_server_empty_audio")
        return SpeechResult(
            audio=audio,
            content_type=str(payload.get("content_type") or "audio/wav"),
            provider=self.name,
            duration_s=float(payload.get("duration_s") or 0.0),
            warning=payload.get("warning"),
        )

    def stream_synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        instructions: str | None = None,
        profile: str | None = None,
        openvoice: str | None = None,
    ):
        """``POST /v1/synthesize/stream``의 NDJSON 이벤트를 하나씩 돌려준다.

        이벤트 종류: ``meta`` · ``audio_chunk`` · ``done`` · ``error``.
        """
        if not self.configured():
            raise RemoteVoiceProviderError("tts_failed", "voice_server_url_not_configured")
        body = json.dumps(
            self._synthesize_payload(
                text, voice=voice, instructions=instructions, profile=profile, openvoice=openvoice
            ),
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/synthesize/stream",
            data=body,
            headers=self._headers("application/json", accept="application/x-ndjson"),
            method="POST",
        )
        code = self._code("tts")
        try:
            resp = self._open(req, timeout=self.timeout_s)  # noqa: S310
        except urllib.error.HTTPError as e:
            cause, detail = _http_error_info(e)
            raise RemoteVoiceProviderError(
                code, cause, status_code=e.code, remote_error=cause.split(":")[-1], detail=detail
            ) from e
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            raise RemoteVoiceProviderError(
                code, f"voice_server_unreachable:{type(e).__name__}"
            ) from e
        with resp:
            for raw in resp:
                line = (
                    raw.decode("utf-8", errors="ignore").strip()
                    if isinstance(raw, (bytes, bytearray))
                    else str(raw).strip()
                )
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event


class FallbackChainProvider(STTProvider, TTSProvider):
    """순서대로 시도하는 Provider 체인. 기본은 ``remote → local → stub``(유료 OpenAI 없음)."""

    def __init__(self, providers: list[tuple[str, Any]]) -> None:
        if not providers:
            raise ValueError("providers required")
        self.providers = list(providers)
        self.chain = [name for name, _ in self.providers]
        self.last_errors: list[dict[str, str]] = []

    @property
    def name(self) -> str:
        return self.chain[0]

    def configured(self) -> bool:
        primary = self.providers[0][1]
        conf = getattr(primary, "configured", None)
        return bool(conf()) if callable(conf) else True

    def available(self) -> dict[str, bool]:
        return {"stt": self.configured(), "tts": self.configured()}

    def _run(self, op: str, *args, **kwargs):
        errors: list[dict[str, str]] = []
        for name, provider in self.providers:
            try:
                result = getattr(provider, op)(*args, **kwargs)
            except Exception as e:  # noqa: BLE001 — 다음 단계로 넘어간다
                errors.append(
                    {
                        "provider": name,
                        "code": str(getattr(e, "code", type(e).__name__)),
                        "cause": str(getattr(e, "cause", str(e)))[:160],
                    }
                )
                continue
            if errors:
                note = (
                    "fallback:"
                    + name
                    + " (from "
                    + ", ".join(f"{err['provider']}:{err['code']}" for err in errors)
                    + ")"
                )
                prev = getattr(result, "warning", None)
                result.warning = f"{note}; {prev}" if prev else note
            self.last_errors = errors
            return result
        self.last_errors = errors
        code = "stt_failed" if op == "transcribe" else "tts_failed"
        raise VoiceProviderError(code, "fallback_chain_exhausted:" + ",".join(self.chain))

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        return self._run(
            "transcribe", data, content_type, filename, family=family, language=language
        )

    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult:
        return self._run("synthesize", text, voice=voice, instructions=instructions)
