"""독립 음성 서버(``voice_server/``)와 백엔드를 잇는 Provider.

- ``RemoteVoiceProvider``: ``VOICE_SERVER_URL``로 음성 서버를 부른다. 서버 API 모양은
  ``api_mode``로 고른다(기본 ``auto``: ``*.hf.space``면 ``gradio``, 아니면 ``fastapi``).
  - ``fastapi``: 기존 ``/v1/transcribe``·``/v1/synthesize``·``/v1/synthesize/stream``
  - ``gradio``: HF 무료 Gradio Space의 REST ``/transcribe``·``/synthesize``·``/health``
  - ``gradio_call``: HF Gradio REST ``POST /gradio_api/call/{api_name}`` → ``event_id`` →
    ``GET /gradio_api/call/{api_name}/{event_id}``(SSE ``event: complete`` + JSON 문자열 1개)
  어느 모드든 추가 비용 0원 경로뿐이다 — 유료 OpenAI 음성 API로 자동 전환하지 않는다.
  ``VOICE_SERVER_TOKEN``은 ``Authorization: Bearer`` 헤더로만 보내고 URL·본문·로그에 남기지 않는다.
  브라우저는 이 주소·토큰을 전혀 모른다(백엔드 환경변수 전용).
- 감정/속도 프리셋: 백엔드 말하기 방식(``preferences.STYLES`` 문장 또는 style 키, 프리셋 이름)을
  ``profiles.py``의 정식 프리셋(calm·warm·urgent·thinking)으로 바꿔 ``profile``로 보낸다.
- ``health()``: ``fastapi``는 ``/health/ready``, ``gradio``/``gradio_call``은 ``/health``를 읽어
  콜드스타트(``cold_start``/``warming_up``)·유휴 휴면 안내를 그대로 돌려준다.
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
import urllib.parse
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
API_MODES = ("auto", "fastapi", "gradio", "gradio_call")
GRADIO_API_PREFIX = "/gradio_api/call"


def normalize_api_mode(value: str | None) -> str:
    """``VOICE_SERVER_API`` 값 정리. 모르는 값은 ``auto``."""
    raw = (value or "auto").strip().lower().replace("-", "_")
    if raw in ("", "auto"):
        return "auto"
    if raw in ("fastapi", "v1"):
        return "fastapi"
    if raw in ("gradio", "gradio_rest", "hf"):
        return "gradio"
    if raw in ("gradio_call", "gradio_api", "call"):
        return "gradio_call"
    return "auto"


def detect_api_mode(base_url: str) -> str:
    """``auto``일 때 주소만 보고: ``*.hf.space`` → ``gradio``, 그 외 → ``fastapi``."""
    host = (urllib.parse.urlsplit((base_url or "").strip()).hostname or "").lower()
    if host.endswith(".hf.space"):
        return "gradio"
    return "fastapi"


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
        api_mode: str = "auto",
        opener: Any = None,
    ) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.token = (token or "").strip()
        self.timeout_s = float(timeout_s)
        self.profile_default = (profile_default or "calm").strip().lower()
        self.openvoice_enabled = (openvoice_enabled or "auto").strip().lower()
        self.api_mode = normalize_api_mode(api_mode)
        self._open = opener or urllib.request.urlopen

    def resolved_mode(self) -> str:
        """실제로 부를 API 모양: ``fastapi`` · ``gradio`` · ``gradio_call``."""
        if self.api_mode == "auto":
            return detect_api_mode(self.base_url)
        return self.api_mode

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

    def _parse_payload(self, payload: dict[str, Any], op: str) -> dict[str, Any]:
        """음성 서버·Gradio API가 오류 JSON(``{"error": ...}``)을 주면 Provider 오류로 바꾼다."""
        if isinstance(payload, dict) and payload.get("error"):
            code = self._code(op)
            remote_error = str(payload.get("error"))[:80]
            detail = str(payload.get("detail") or "")[:200]
            raise RemoteVoiceProviderError(
                code,
                f"voice_server_remote:{remote_error}",
                remote_error=remote_error,
                detail=detail,
            )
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
        lang = (language or "ko")[:8]
        mode = self.resolved_mode()
        if mode == "gradio_call":
            encoded = base64.b64encode(data).decode("ascii")
            payload = self._parse_payload(
                self._gradio_call("transcribe", [encoded, lang], op="stt"), "stt"
            )
        else:
            boundary = f"----kchvoice{secrets.token_hex(8)}"
            safe_name = (
                _SAFE_FILENAME.sub("_", filename or "audio.wav").strip()[:120] or "audio.wav"
            )
            parts: list[bytes] = [
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
                    f"Content-Type: {content_type or 'application/octet-stream'}\r\n\r\n"
                ).encode()
                + data
                + b"\r\n"
            ]
            parts.append(
                (
                    f"--{boundary}\r\nContent-Disposition: form-data; "
                    f'name="language"\r\n\r\n{lang}\r\n'
                ).encode()
            )
            parts.append(f"--{boundary}--\r\n".encode())
            path = "/transcribe" if mode == "gradio" else "/v1/transcribe"
            req = urllib.request.Request(
                f"{self.base_url}{path}",
                data=b"".join(parts),
                headers=self._headers(f"multipart/form-data; boundary={boundary}"),
                method="POST",
            )
            payload = self._parse_payload(self._open_json(req, "stt"), "stt")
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
        payload_out = self._synthesize_payload(
            text, voice=voice, instructions=instructions, profile=profile, openvoice=openvoice
        )
        mode = self.resolved_mode()
        if mode == "gradio_call":
            payload = self._parse_payload(
                self._gradio_call(
                    "synthesize",
                    [
                        payload_out["text"],
                        payload_out["profile"],
                        payload_out["openvoice"],
                        payload_out.get("voice", ""),
                    ],
                    op="tts",
                ),
                "tts",
            )
        else:
            body = json.dumps(payload_out, ensure_ascii=False).encode("utf-8")
            path = "/synthesize" if mode == "gradio" else "/v1/synthesize"
            req = urllib.request.Request(
                f"{self.base_url}{path}",
                data=body,
                headers=self._headers("application/json"),
                method="POST",
            )
            payload = self._parse_payload(self._open_json(req, "tts"), "tts")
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

    # ── HF 무료 Gradio Space REST (/gradio_api/call/{api_name}) ─────────────────

    def _gradio_call(self, api_name: str, data: list[Any], *, op: str) -> dict[str, Any]:
        """Gradio REST 2단계 호출: POST ``/gradio_api/call/{api_name}`` → GET ``…/{event_id}``(SSE).

        Gradio API 결과는 <b>JSON 문자열 1개</b>(``data: ["{…}"]``)로 돌아온다 — 그 문자열을
        dict로 바꿔 돌려준다. ``event: error``·빈 응답·끝까지 ``complete`` 없음은 Provider 오류다.
        """
        code = self._code(op)
        post_req = urllib.request.Request(
            f"{self.base_url}{GRADIO_API_PREFIX}/{api_name}",
            data=json.dumps({"data": data}, ensure_ascii=False).encode("utf-8"),
            headers=self._headers("application/json"),
            method="POST",
        )
        start = self._open_json(post_req, op)
        if start.get("error"):
            remote_error = str(start.get("error"))[:80]
            raise RemoteVoiceProviderError(
                code,
                f"voice_server_remote:{remote_error}",
                remote_error=remote_error,
                detail=str(start.get("detail") or "")[:200],
            )
        event_id = start.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise RemoteVoiceProviderError(code, "voice_server_bad_payload:event_id")
        sse_req = urllib.request.Request(
            f"{self.base_url}{GRADIO_API_PREFIX}/{api_name}/{event_id}",
            headers=self._headers("application/json", accept="text/event-stream"),
            method="GET",
        )
        try:
            resp = self._open(sse_req, timeout=self.timeout_s)  # noqa: S310
        except urllib.error.HTTPError as e:
            cause, detail = _http_error_info(e)
            raise RemoteVoiceProviderError(
                code, cause, status_code=e.code, remote_error=cause.split(":")[-1], detail=detail
            ) from e
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            raise RemoteVoiceProviderError(
                code, f"voice_server_unreachable:{type(e).__name__}"
            ) from e
        event: str | None = None
        data_lines: list[str] = []
        with resp:
            for raw in resp:
                line = (
                    raw.decode("utf-8", errors="ignore").strip()
                    if isinstance(raw, (bytes, bytearray))
                    else str(raw).strip()
                )
                if not line:
                    if event == "complete" and data_lines:
                        return self._parse_gradio_result("\n".join(data_lines), code)
                    event, data_lines = None, []
                    continue
                if line.startswith("event:"):
                    event = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data_lines.append(line.split(":", 1)[1].strip())
                elif line.startswith(":"):
                    continue  # SSE 주석(heartbeat 등)
                if event == "error":
                    detail = " ".join(data_lines)[:200]
                    raise RemoteVoiceProviderError(
                        code,
                        "voice_server_gradio:error",
                        remote_error="gradio_error",
                        detail=detail,
                    )
        if event == "complete" and data_lines:
            return self._parse_gradio_result("\n".join(data_lines), code)
        raise RemoteVoiceProviderError(code, "voice_server_gradio_no_complete")

    def _parse_gradio_result(self, raw_data: str, code: str) -> dict[str, Any]:
        """SSE ``data: ["{json string}"]`` → dict.

        Gradio 5/6은 JSON 배열을 주고, 문자열은 JSON 문자열 하나로 이스케이프된다.
        """
        try:
            values = json.loads(raw_data)
        except ValueError as e:
            raise RemoteVoiceProviderError(code, "voice_server_gradio_bad_sse") from e
        if isinstance(values, list):
            if not values:
                raise RemoteVoiceProviderError(code, "voice_server_gradio_empty_result")
            value = values[0]
        else:
            value = values
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError as e:
                raise RemoteVoiceProviderError(code, "voice_server_gradio_bad_json") from e
        if not isinstance(value, dict):
            raise RemoteVoiceProviderError(code, "voice_server_gradio_bad_payload")
        return value

    # ── 상태 확인(콜드스타트·휴면 안내 포함) ──────────────────────────────────

    def health(self) -> dict[str, Any]:
        """음성 서버 상태를 읽는다. fastapi는 ``/health/ready``, gradio는 ``/health``를 그대로 쓴다.

        콜드스타트(503 ``warming_up``)도 오류로 던지지 않고 HTTP 상태와 본문을 함께 돌려준다.
        """
        if not self.configured():
            raise RemoteVoiceProviderError("tts_failed", "voice_server_url_not_configured")
        mode = self.resolved_mode()
        path = "/health/ready" if mode == "fastapi" else "/health"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers("application/json", accept="application/json"),
            method="GET",
        )
        http_status = 200
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                raw = resp.read()
                http_status = int(getattr(resp, "status", 200) or 200)
        except urllib.error.HTTPError as e:
            http_status = int(e.code)
            try:
                raw = e.read()[:4096]
            except Exception:  # noqa: BLE001
                raw = b""
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            raise RemoteVoiceProviderError(
                "tts_failed", f"voice_server_unreachable:{type(e).__name__}"
            ) from e
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError as e:
            raise RemoteVoiceProviderError("tts_failed", "voice_server_invalid_json") from e
        if not isinstance(payload, dict):
            raise RemoteVoiceProviderError("tts_failed", "voice_server_bad_payload")
        out = dict(payload)
        out.setdefault("status", "ready" if http_status < 400 else "warming_up")
        out["http_status"] = http_status
        out["mode"] = mode
        return out

    def stream_synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        instructions: str | None = None,
        profile: str | None = None,
        openvoice: str | None = None,
    ):
        """스트림 합성 이벤트를 하나씩 돌려준다: ``meta`` · ``audio_chunk`` · ``done`` · ``error``.

        - ``fastapi``: ``POST /v1/synthesize/stream``의 NDJSON을 그대로 읽는다.
        - ``gradio``/``gradio_call``: 무료 Gradio 앱에는 문장별 스트림 엔드포인트가 없어
          ``synthesize``를 한 번 불러 **청크 1개**의 ``meta → audio_chunk → done``으로 흉내 낸다
          (가짜 청크를 만들지 않는다 — 실제 합성 결과 1개만 흘려보낸다).
        """
        if not self.configured():
            raise RemoteVoiceProviderError("tts_failed", "voice_server_url_not_configured")
        mode = self.resolved_mode()
        if mode != "fastapi":
            profile_key = self.resolve_profile(
                voice=voice, instructions=instructions, profile=profile
            )
            payload = self._synthesize_payload(
                text, voice=voice, instructions=instructions, profile=profile, openvoice=openvoice
            )
            yield {
                "type": "meta",
                "provider": "voice_server_gradio",
                "contract_version": "voice-server-stream-v1",
                "voice_profile": payload.get("voice_profile") or {"key": profile_key},
                "chunks": 1,
                "content_type": "audio/wav",
                "fallback_chain": ["melotts", "browser_tts", "text"],
                "mode": mode,
            }
            try:
                result = self.synthesize(
                    text,
                    voice=voice,
                    instructions=instructions,
                    profile=profile,
                    openvoice=openvoice,
                )
            except VoiceProviderError as e:
                yield {
                    "type": "error",
                    "index": 0,
                    "error": getattr(e, "code", "tts_failed"),
                    "detail": str(getattr(e, "cause", e))[:200],
                    "fallback_chain": ["browser_tts", "text"],
                }
                return
            yield {
                "type": "audio_chunk",
                "index": 0,
                "text": (text or "").strip(),
                "audio_base64": base64.b64encode(result.audio).decode("ascii"),
                "content_type": result.content_type,
                "provider": self.name,
                "engine": None,
                "duration_s": result.duration_s,
                "warning": result.warning,
                "mode": mode,
            }
            yield {
                "type": "done",
                "chunks": 1,
                "audio_chunks": 1,
                "engine": None,
                "fallback_chain": ["melotts", "browser_tts", "text"],
                "warning": result.warning,
                "cancelled": False,
                "mode": mode,
            }
            return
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
