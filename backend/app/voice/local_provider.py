"""오픈소스 로컬 음성 Provider (API 호출료 없음, 서버 CPU·메모리 사용).

- STT: faster-whisper (CTranslate2, CPU int8 기본, 한국어 language="ko")
- TTS: MeloTTS 한국어(KR) — 라이선스 MIT. OpenVoice V2 톤 변환은 별도 단계(미구현)
- 의존성은 선택 설치: `uv pip install -r requirements-voice-local.txt`
  (uv.lock·Render 이미지에 넣지 않음)
- 모델 파일은 처음 쓸 때 Hugging Face에서 내려받는다(수백 MB). 없거나 막히면 available()=False → 503
- 원본 음성은 메모리에서만 처리하고 디스크에 남기지 않는다(TTS 임시 wav는 즉시 삭제)
- 금액·날짜 인식 결과는 글자로만 돌려준다. 기록 변경은 사용자가 확인한 뒤 기존 API로만 일어난다
"""

from __future__ import annotations

import io
import os
import tempfile
import threading
from typing import Any

from .provider import (
    SpeechResult,
    STTProvider,
    TranscriptionResult,
    TTSProvider,
    VoiceProviderError,
)

_LOCK = threading.Lock()


class LocalVoiceProvider(STTProvider, TTSProvider):
    name = "local"

    def __init__(
        self,
        *,
        stt_model: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        tts_speed: float = 1.0,
    ) -> None:
        self.stt_model, self.device, self.compute_type, self.tts_speed = (
            stt_model,
            device,
            compute_type,
            tts_speed,
        )
        self._stt: Any = None
        self._tts: Any = None
        self._speaker: Any = None

    # 설치 여부만 본다 (모델 다운로드는 첫 호출 때)
    @staticmethod
    def available() -> dict[str, bool]:
        import importlib.util

        return {
            "stt": importlib.util.find_spec("faster_whisper") is not None,
            "tts": importlib.util.find_spec("melo") is not None,
        }

    def _whisper(self):
        with _LOCK:
            if self._stt is None:
                from faster_whisper import WhisperModel

                self._stt = WhisperModel(
                    self.stt_model, device=self.device, compute_type=self.compute_type
                )
        return self._stt

    def _melo(self):
        with _LOCK:
            if self._tts is None:
                from melo.api import TTS

                self._tts = TTS(language="KR", device=self.device)
                self._speaker = self._tts.hps.data.spk2id["KR"]
        return self._tts, self._speaker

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
        try:
            segments, info = self._whisper().transcribe(
                io.BytesIO(data), language=language or "ko", vad_filter=True, beam_size=1
            )
            text = "".join(s.text for s in segments).strip()
        except Exception as e:  # 모델 다운로드 실패·손상된 오디오 포함
            raise VoiceProviderError("stt_failed", type(e).__name__) from e
        return TranscriptionResult(
            transcript=text,
            duration_s=float(getattr(info, "duration", 0.0) or 0.0),
            provider=self.name,
            language=language or "ko",
        )

    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult:
        if not self.available()["tts"]:
            raise VoiceProviderError("tts_unavailable", "melo not installed")
        speed = {"careful": 0.9, "calm": 0.97, "bright": 1.05, "relief": 0.97}.get(
            voice or "", self.tts_speed
        )
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            model, speaker = self._melo()
            model.tts_to_file((text or "")[:1000], speaker, path, speed=speed)
            with open(path, "rb") as f:
                audio = f.read()
        except Exception as e:
            raise VoiceProviderError("tts_failed", type(e).__name__) from e
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return SpeechResult(audio=audio, content_type="audio/wav", provider=self.name)
