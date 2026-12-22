"""오픈소스 로컬 음성 Provider (API 호출료 없음, 서버 CPU·메모리 사용).

- STT: faster-whisper (CTranslate2, CPU int8 기본, 한국어 language="ko") — ``FasterWhisperAdapter``
- TTS: MeloTTS 한국어(KR) — ``MeloTTSAdapter`` (라이선스 MIT)
- 톤 변환: **MeloTTS 합성 → OpenVoice V2 ``ToneColorConverter`` (선택) → 반환**을 실제 합성
  경로에 배선. ``OPENVOICE_ENABLED=auto|true|false``. 기준 음성
  (``VOICE_OPENVOICE_REFERENCE`` + 동의 sidecar)·체크포인트(``VOICE_OPENVOICE_CHECKPOINTS``)·
  패키지가 모두 있고 변환이 성공할 때만 바꿔 끼운다.
  **기준 음성 미등록·동의 미완료·변환 실패·타임아웃(예외) 시에는 조용히 MeloTTS 원본으로 폴백**하고
  ``SpeechResult.warning``에 이유를 남긴다. 유료 OpenAI 음성 API로는 절대 자동 전환하지 않는다
  (화면은 502/503을 받으면 브라우저 TTS → 글로 내려간다: ``frontend/lib/voice-play.ts``).
- 감정/속도 프리셋(``profiles.py``): calm/neutral · warm/reassuring · urgent/alert ·
  thinking/briefing. MeloTTS에는 ``speed``, OpenVoice에는 ``tau``(톤 강도)로 반영한다.
- VAD: faster-whisper ``vad_filter=True`` + ``app.voice.vad`` 자체 음량/Silero VAD
- 어댑터 계약은 ``app/voice/adapters.py``에 있다. 의존성은 선택 설치:
  ``uv pip install -r requirements-voice-local.txt`` (uv.lock·Render 이미지에 넣지 않음).
  모델 파일은 처음 쓸 때 Hugging Face에서 내려받는다(수백 MB). 없거나 막히면 available()=False
  → 503.
  원본 음성은 메모리에서만 처리하고 디스크에 남기지 않는다(TTS 임시 wav는 즉시 삭제).
  금액·날짜 인식 결과는 글자로만 돌려준다. 기록 변경은 사용자가 확인한 뒤 기존 API로만 일어난다.
"""

from __future__ import annotations

import json
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import profiles as vprofiles
from .adapters import FasterWhisperAdapter, MeloTTSAdapter, OpenVoiceAdapter, adapter_catalog
from .provider import (
    SpeechResult,
    STTProvider,
    TranscriptionResult,
    TTSProvider,
    VoiceProviderError,
)


def _openvoice_mode(value: str | None) -> str:
    raw = (value or "auto").strip().lower()
    if raw in ("true", "1", "on", "yes"):
        return "true"
    if raw in ("false", "0", "off", "no"):
        return "false"
    return "auto"


def _read_consent_sidecar(reference: pathlib.Path) -> dict[str, Any] | None:
    """``<reference>.consent.json`` → ``adapters.consent_record_ok`` 형식의 기록."""
    sidecar = pathlib.Path(str(reference) + ".consent.json")
    if not sidecar.is_file():
        return None
    try:
        rec = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or rec.get("consent") is not True:
        return None
    source = str(rec.get("source") or "").strip().lower()
    if source in ("written_consent", "cc0", "public_domain"):
        source = "licensed"
    if source not in ("self_recorded", "licensed"):
        return None
    return {
        "consent": True,
        "source": source,
        "reference": str(rec.get("reference") or reference.name),
    }


class LocalVoiceProvider(STTProvider, TTSProvider):
    name = "local"

    def __init__(
        self,
        *,
        stt_model: str = "small",
        device: str = "cpu",
        compute_type: str | None = None,
        tts_speed: float = 1.0,
        openvoice_enabled: str | None = None,
        profile_default: str | None = None,
        openvoice_adapter: Any = None,
        openvoice_timeout_s: float | None = None,
    ) -> None:
        # 기본 정밀도: CPU는 int8, CUDA는 float16 (adapters.FasterWhisperAdapter 문서와 같은 값)
        resolved = compute_type or ("float16" if str(device).startswith("cuda") else "int8")
        self.stt_model, self.device, self.compute_type, self.tts_speed = (
            stt_model,
            device,
            resolved,
            tts_speed,
        )
        self._stt = FasterWhisperAdapter(model=stt_model, device=device, compute_type=resolved)
        self._tts = MeloTTSAdapter(device=device, speed=tts_speed)
        self._openvoice = openvoice_adapter or OpenVoiceAdapter(device=device)
        self._openvoice_enabled = _openvoice_mode(
            openvoice_enabled
            if openvoice_enabled is not None
            else os.environ.get("OPENVOICE_ENABLED")
        )
        self._profile_default = profile_default or os.environ.get("VOICE_PROFILE_DEFAULT") or "calm"
        try:
            self._openvoice_timeout_s = float(
                openvoice_timeout_s
                if openvoice_timeout_s is not None
                else (os.environ.get("VOICE_OPENVOICE_TIMEOUT_S") or 30.0)
            )
        except ValueError:
            self._openvoice_timeout_s = 30.0
        self.last_openvoice: dict[str, Any] = {
            "mode": self._openvoice_enabled,
            "applied": False,
            "reason": "not_called",
        }

    @staticmethod
    def available() -> dict[str, bool]:
        """설치 여부만 본다 (모델 다운로드는 첫 호출 때)."""
        return {
            "stt": FasterWhisperAdapter.is_installed(),
            "tts": MeloTTSAdapter.is_installed(),
        }

    @staticmethod
    def adapters() -> list[dict]:
        return adapter_catalog()

    def transcribe(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        *,
        family: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        if not self.available()["stt"]:
            raise VoiceProviderError("stt_unavailable", "faster_whisper not installed")
        return self._stt.transcribe(data, language=language or "ko", vad_filter=True, beam_size=1)

    def _apply_openvoice(self, audio: bytes, profile_key: str) -> tuple[bytes, str | None]:
        """OpenVoice V2 톤 변환 시도 → (오디오, warning). 실패·미연결은 MeloTTS 원본 그대로."""
        mode = self._openvoice_enabled
        profile = vprofiles.PROFILES[profile_key]
        if mode == "false":
            self.last_openvoice = {"mode": mode, "applied": False, "reason": "disabled"}
            return audio, None

        def skip(reason: str, *, warn: bool) -> tuple[bytes, str | None]:
            self.last_openvoice = {"mode": mode, "applied": False, "reason": reason}
            return audio, (f"openvoice_fallback:melotts ({reason})" if warn else None)

        ref_env = (os.environ.get("VOICE_OPENVOICE_REFERENCE") or "").strip()
        if not ref_env:
            return skip("no_reference_voice", warn=mode == "true")
        ref_path = pathlib.Path(ref_env).expanduser()
        if not ref_path.is_file():
            return skip("reference_missing", warn=mode == "true")
        consent = _read_consent_sidecar(ref_path)
        if consent is None:
            return skip("consent_required", warn=mode == "true")
        if not self._openvoice.is_installed():
            return skip("openvoice_not_installed", warn=mode == "true")
        ckpt = (os.environ.get("VOICE_OPENVOICE_CHECKPOINTS") or "").strip()
        if not ckpt or not pathlib.Path(ckpt).exists():
            return skip("checkpoints_missing", warn=mode == "true")
        try:
            # 변환이 길어지면 기다리지 않고 MeloTTS 원본으로 폴백(스레드는 끝까지 돌 수 있음)
            executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="openvoice-convert")
            future = executor.submit(
                self._openvoice.convert,
                audio,
                reference_voice=ref_path.read_bytes(),
                consent_record=consent,
                tau=profile.tau,
            )
            try:
                converted = future.result(timeout=max(0.01, self._openvoice_timeout_s))
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
        except TimeoutError:
            return skip(f"timeout:{self._openvoice_timeout_s:g}s", warn=True)
        except Exception as e:  # noqa: BLE001 — 변환 실패는 MeloTTS 원본으로 자동 복구
            code = getattr(e, "code", None) or type(e).__name__
            return skip(f"conversion_failed:{code}", warn=True)
        if not converted:
            return skip("empty_converted", warn=True)
        self.last_openvoice = {
            "mode": mode,
            "applied": True,
            "reason": "applied",
            "profile": profile_key,
            "tau": profile.tau,
        }
        return converted, None

    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult:
        if not self.available()["tts"]:
            raise VoiceProviderError("tts_unavailable", "melo not installed")
        profile_key = vprofiles.resolve_for_call(
            voice=voice, instructions=instructions, default=self._profile_default
        )
        profile = vprofiles.PROFILES[profile_key]
        # 프리셋 이름을 직접 준 경우(calm/warm/urgent/thinking/neutral/…)는 프리셋 속도를,
        # 기존 말하기 방식(calm/bright/careful/relief)은 MeloTTSAdapter의 LOCAL_SPEEDS를 쓴다.
        speed = profile.speed if vprofiles.resolve_key(voice) is not None else None
        speech = self._tts.synthesize(text, voice=voice, instructions=instructions, speed=speed)
        audio, warning = self._apply_openvoice(speech.audio, profile_key)
        return SpeechResult(
            audio=audio,
            content_type=speech.content_type,
            provider="local",
            duration_s=speech.duration_s,
            warning=warning,
        )
