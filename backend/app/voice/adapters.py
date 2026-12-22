"""무료(로컬) STT·TTS 독립 어댑터 계약과 후보 구현.

Provider(``provider.py``)가 OpenAI·stub·local 전체를 고르는 창구라면, 이 모듈은 그중
**로컬 오픈소스 모델**을 서로 갈아 끼울 수 있는 작은 계약으로 나눈다.

- ``STTAdapter`` — 음성 바이트 → 전사 텍스트
- ``TTSAdapter`` — 글 → 음성 바이트(임시 파일은 쓰고 바로 지운다)
- ``VoiceConversionAdapter`` — 톤 변환(OpenVoice V2 후보). 라이선스는 MIT지만 음성 복제는
  **직접 녹음했거나 사용 권한을 확보한 음성만** 허용한다. 그런 음성이 없으면 연결하지 않는다.

후보 3종(``adapter_catalog()``):
| 어댑터 | 종류 | 라이선스 | 상태 |
|---|---|---|---|
| faster-whisper | STT | MIT | 선택 설치 시 사용 (ko, CPU int8, VAD 필터) |
| MeloTTS (KR) | TTS | MIT | 선택 설치 시 사용 |
| OpenVoice V2 | 음성 변환 | MIT | 후보 · 권한 확보 음성 필요 → 미연결 |

실제 패키지는 ``backend/requirements-voice-local.txt``로 선택 설치하고 uv.lock·배포 이미지에는
넣지 않는다. 패키지가 없으면 ``available()=False`` → API 503(가짜 전사·무음으로 대체하지 않음).
"""

from __future__ import annotations

import importlib.util
import io
import os
import sys
import tempfile
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass

from .provider import (
    SpeechResult,
    TranscriptionResult,
    VoiceProviderError,
)

_LOCK = threading.Lock()
LOCAL_SPEEDS = {"careful": 0.9, "calm": 0.97, "bright": 1.05, "relief": 0.97}


@dataclass(frozen=True)
class AdapterStatus:
    kind: str  # "stt" | "tts" | "voice_conversion"
    name: str
    license: str
    installed: bool
    available: bool
    candidate: bool
    reason: str = ""

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "name": self.name,
            "license": self.license,
            "installed": self.installed,
            "available": self.available,
            "candidate": self.candidate,
            "reason": self.reason,
        }


def _installed(module_name: str) -> bool:
    """패키지 설치 여부. sys.modules에 있으면 설치로 본다(테스트의 가짜 모듈 포함)."""
    if module_name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


class STTAdapter(ABC):
    name = "stt"
    license = ""
    module_name = ""

    @classmethod
    def status(cls) -> AdapterStatus:
        installed = _installed(cls.module_name)
        return AdapterStatus(
            kind="stt",
            name=cls.name,
            license=cls.license,
            installed=installed,
            available=installed,
            candidate=False,
            reason="" if installed else f"{cls.module_name} not installed",
        )

    @classmethod
    def is_installed(cls) -> bool:
        return _installed(cls.module_name)

    @abstractmethod
    def transcribe(
        self, data: bytes, *, language: str = "ko", vad_filter: bool = True, beam_size: int = 1
    ) -> TranscriptionResult: ...


class TTSAdapter(ABC):
    name = "tts"
    license = ""
    module_name = ""

    @classmethod
    def status(cls) -> AdapterStatus:
        installed = _installed(cls.module_name)
        return AdapterStatus(
            kind="tts",
            name=cls.name,
            license=cls.license,
            installed=installed,
            available=installed,
            candidate=False,
            reason="" if installed else f"{cls.module_name} not installed",
        )

    @classmethod
    def is_installed(cls) -> bool:
        return _installed(cls.module_name)

    @abstractmethod
    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult: ...


class VoiceConversionAdapter(ABC):
    name = "voice_conversion"
    license = "MIT"
    module_name = "openvoice"

    @classmethod
    def status(cls) -> AdapterStatus:
        installed = _installed(cls.module_name)
        return AdapterStatus(
            kind="voice_conversion",
            name=cls.name,
            license=cls.license,
            installed=installed,
            available=False,  # 권한 확보 음성이 생기기 전에는 켜지 않는다
            candidate=True,
            reason="not_connected: 직접 녹음·사용 권한을 확보한 음성만 허용 (캐릭터 목소리 미확보)",
        )

    @abstractmethod
    def convert(
        self, source_audio: bytes, *, reference_voice: bytes, out_format: str = "wav"
    ) -> bytes: ...


class FasterWhisperAdapter(STTAdapter):
    name = "faster-whisper"
    license = "MIT"
    module_name = "faster_whisper"

    def __init__(
        self,
        *,
        model: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        self.model_name, self.device, self.compute_type = model, device, compute_type
        self._model = None

    def _whisper(self):
        with _LOCK:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.model_name, device=self.device, compute_type=self.compute_type
                )
        return self._model

    def transcribe(
        self, data: bytes, *, language: str = "ko", vad_filter: bool = True, beam_size: int = 1
    ) -> TranscriptionResult:
        if not self.is_installed():
            raise VoiceProviderError("stt_unavailable", "faster_whisper not installed")
        try:
            segments, info = self._whisper().transcribe(
                io.BytesIO(data),
                language=language or "ko",
                vad_filter=vad_filter,
                beam_size=beam_size,
            )
            text = "".join(s.text for s in segments).strip()
        except Exception as e:  # 모델 다운로드 실패·손상된 오디오 포함
            raise VoiceProviderError("stt_failed", type(e).__name__) from e
        return TranscriptionResult(
            transcript=text,
            duration_s=float(getattr(info, "duration", 0.0) or 0.0),
            provider="local",
            language=language or "ko",
        )


class MeloTTSAdapter(TTSAdapter):
    name = "melotts-kr"
    license = "MIT"
    module_name = "melo"

    def __init__(self, *, device: str = "cpu", speed: float = 1.0) -> None:
        self.device, self.speed = device, speed
        self._tts = None
        self._speaker = None

    def _melo(self):
        with _LOCK:
            if self._tts is None:
                from melo.api import TTS

                self._tts = TTS(language="KR", device=self.device)
                self._speaker = self._tts.hps.data.spk2id["KR"]
        return self._tts, self._speaker

    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult:
        if not self.is_installed():
            raise VoiceProviderError("tts_unavailable", "melo not installed")
        speed = LOCAL_SPEEDS.get(voice or "", self.speed)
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
        return SpeechResult(audio=audio, content_type="audio/wav", provider="local")


class OpenVoiceAdapter(VoiceConversionAdapter):
    """OpenVoice V2 톤 변환 후보. 직접 녹음·권한 확보 음성이 없으면 연결하지 않는다."""

    name = "openvoice-v2"

    def convert(
        self, source_audio: bytes, *, reference_voice: bytes, out_format: str = "wav"
    ) -> bytes:
        raise VoiceProviderError(
            "tts_adapter_unavailable",
            "openvoice not connected: reference voice consent required",
        )


ADAPTERS: dict[str, type] = {
    "faster_whisper": FasterWhisperAdapter,
    "melotts": MeloTTSAdapter,
    "openvoice": OpenVoiceAdapter,
}


def adapter_catalog() -> list[dict]:
    """후보 어댑터 3종의 설치·사용 가능 상태. 화면·문서가 같은 값을 본다."""
    return [
        FasterWhisperAdapter.status().as_dict(),
        MeloTTSAdapter.status().as_dict(),
        OpenVoiceAdapter.status().as_dict(),
    ]
