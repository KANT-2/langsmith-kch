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
| OpenVoice V2 | 음성 변환 | MIT | 후보 · 직접 녹음·동의 기록이 있는 기준 음성만 (기본 미연결) |
| Silero VAD | 발화 구간 | MIT | 선택 설치 시 사용 · 없으면 음량 VAD로 자동 대체 |

실제 패키지는 ``backend/requirements-voice-local.txt``로 선택 설치하고 uv.lock·배포 이미지에는
넣지 않는다. 패키지가 없으면 ``available()=False`` → API 503(가짜 전사·무음으로 대체하지 않음).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .provider import (
    SpeechResult,
    TranscriptionResult,
    VoiceProviderError,
)

_LOCK = threading.Lock()
LOCAL_SPEEDS = {"careful": 0.9, "calm": 0.97, "bright": 1.05, "relief": 0.97}


@dataclass(frozen=True)
class AdapterStatus:
    kind: str  # "stt" | "tts" | "voice_conversion" | "vad"
    name: str
    license: str
    installed: bool
    available: bool
    candidate: bool
    reason: str = ""
    range: str = ""

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "name": self.name,
            "license": self.license,
            "installed": self.installed,
            "available": self.available,
            "candidate": self.candidate,
            "reason": self.reason,
            "range": self.range,
        }


def model_cache_dir() -> pathlib.Path:
    """모델 캐시 폴더. VOICE_MODEL_CACHE → 없으면 플랫폼 기본 캐시 (Windows: LOCALAPPDATA)."""
    env = (os.environ.get("VOICE_MODEL_CACHE") or "").strip()
    if env:
        return pathlib.Path(env).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home() / "AppData" / "Local")
        return pathlib.Path(base) / "ttedon-voice"
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Caches" / "ttedon-voice"
    xdg = os.environ.get("XDG_CACHE_HOME") or str(pathlib.Path.home() / ".cache")
    return pathlib.Path(xdg) / "ttedon-voice"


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
    range = "한국어 음성 → 글자 (로컬 CPU·GPU)"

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
            range=cls.range,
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
    range = "글자 → 한국어 음성 (로컬 CPU·GPU)"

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
            range=cls.range,
        )

    @classmethod
    def is_installed(cls) -> bool:
        return _installed(cls.module_name)

    @abstractmethod
    def synthesize(
        self, text: str, *, voice: str | None = None, instructions: str | None = None
    ) -> SpeechResult: ...


class VoiceConversionAdapter(ABC):
    """톤 변환(목소리 바꾸기). 직접 녹음했거나 사용 권한을 문서로 확보한 기준 음성만 받는다."""

    name = "voice_conversion"
    license = "MIT"
    module_name = "openvoice"
    range = "합성 음성의 톤 변환 — 음성 복제가 아니며, 동의 기록이 있는 기준 음성만"

    @classmethod
    def is_installed(cls) -> bool:
        return _installed(cls.module_name)

    @classmethod
    def status(cls) -> AdapterStatus:
        installed = _installed(cls.module_name)
        ref = (os.environ.get("VOICE_OPENVOICE_REFERENCE") or "").strip()
        ckpt = (os.environ.get("VOICE_OPENVOICE_CHECKPOINTS") or "").strip()
        ready = False
        reason = "not_connected: 직접 녹음·사용 권한을 확보한 음성만 허용 (캐릭터 목소리 미확보)"
        if installed and ref and ckpt:
            ready = _consent_ok(ref)
            reason = (
                "ready: 동의 기록과 체크포인트가 있어 사용할 수 있어요"
                if ready
                else "consent_required: 기준 음성 옆 <reference>.consent.json 에 "
                '{"consent": true, "source": "self_recorded"} 필요'
            )
        elif installed:
            reason = "not_connected: VOICE_OPENVOICE_REFERENCE·VOICE_OPENVOICE_CHECKPOINTS 필요"
        return AdapterStatus(
            kind="voice_conversion",
            name=cls.name,
            license=cls.license,
            installed=installed,
            available=ready,
            candidate=True,
            reason=reason,
            range=cls.range,
        )

    @abstractmethod
    def convert(
        self,
        source_audio: bytes,
        *,
        reference_voice: bytes | None,
        consent_record: dict[str, Any] | None = None,
        out_format: str = "wav",
        tau: float = 0.3,
    ) -> bytes: ...


def _consent_ok(reference_path: str) -> bool:
    """기준 음성 옆 동의 기록(.consent.json)이 있고 consent=true 이며 source가 자기녹음일 때만."""
    sidecar = pathlib.Path(reference_path + ".consent.json")
    if not sidecar.exists():
        return False
    try:
        rec = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(
        isinstance(rec, dict)
        and rec.get("consent") is True
        and rec.get("source") in ("self_recorded", "licensed")
        and rec.get("reference") in (None, pathlib.Path(reference_path).name)
    )


def consent_record_ok(record: dict[str, Any] | None) -> bool:
    """요청에 실린 동의 기록 검증. 자기 녹음 또는 라이선스 문서가 있어야 한다."""
    if not isinstance(record, dict):
        return False
    if record.get("consent") is not True:
        return False
    if record.get("source") not in ("self_recorded", "licensed"):
        return False
    return isinstance(record.get("reference"), str) and bool(record["reference"].strip())


class FasterWhisperAdapter(STTAdapter):
    name = "faster-whisper"
    license = "MIT"
    module_name = "faster_whisper"
    range = "한국어 음성 → 글자 (CPU int8 기본, GPU는 device=cuda·compute_type=float16)"

    def __init__(
        self,
        *,
        model: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: str | pathlib.Path | None = None,
    ) -> None:
        self.model_name, self.device, self.compute_type = model, device, compute_type
        self.download_root = (
            str(download_root) if download_root else str(model_cache_dir() / "whisper")
        )
        self._model = None

    def _whisper(self):
        with _LOCK:
            if self._model is None:
                from faster_whisper import WhisperModel

                pathlib.Path(self.download_root).mkdir(parents=True, exist_ok=True)
                self._model = WhisperModel(
                    self.model_name,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=self.download_root,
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
    range = "한국어 글자 → 음성 (KR 화자 1종, CPU 기본)"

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
        self,
        text: str,
        *,
        voice: str | None = None,
        instructions: str | None = None,
        speed: float | None = None,
    ) -> SpeechResult:
        if not self.is_installed():
            raise VoiceProviderError("tts_unavailable", "melo not installed")
        # 말하기 방식(style)은 OpenAI는 instructions로, 로컬 TTS는 속도로 반영한다.
        # 호출자는 voice=목소리 ID, instructions=preferences.STYLES 문장을 넘긴다
        # (voice에는 style 키가 아니다). 프리셋(profiles.py)을 직접 준 경우 speed로 덮어쓴다.
        style = voice if voice in LOCAL_SPEEDS else None
        if style is None and instructions:
            from .preferences import STYLES

            style = next((k for k, text in STYLES.items() if text == instructions), None)
        resolved_speed = (
            float(speed) if speed is not None else LOCAL_SPEEDS.get(style or "", self.speed)
        )
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            model, speaker = self._melo()
            model.tts_to_file((text or "")[:1000], speaker, path, speed=resolved_speed)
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
    """OpenVoice V2 톤 변환 후보. 동의 기록이 있는 기준 음성·체크포인트가 있어야만 동작한다.

    적용 범위: 합성된 한국어 음성(MeloTTS 등)의 톤을 캐릭터 목소리(직접 녹음·권한 확보)로 바꾸는
    후처리만 맡는다. 음성 복제·화자 사칭에는 쓰지 않는다. MIT 라이선스(코드)와 별개로
    목소리 자체의 사용 권한은 별도 동의 기록으로 확인한다.
    """

    name = "openvoice-v2"

    def __init__(self, *, device: str = "cpu") -> None:
        self.device = device

    def convert(
        self,
        source_audio: bytes,
        *,
        reference_voice: bytes | None,
        consent_record: dict[str, Any] | None = None,
        out_format: str = "wav",
        tau: float = 0.3,
    ) -> bytes:
        """합성음의 톤을 기준 음성(동의 기록 있음)으로 바꾼다. ``tau``는 톤 강도(기본 0.3)."""
        if not self.is_installed():
            raise VoiceProviderError("tts_adapter_unavailable", "openvoice not installed")
        ckpt = (os.environ.get("VOICE_OPENVOICE_CHECKPOINTS") or "").strip()
        if not ckpt or not pathlib.Path(ckpt).exists():
            raise VoiceProviderError(
                "tts_adapter_unavailable", "VOICE_OPENVOICE_CHECKPOINTS missing"
            )
        if not reference_voice or not consent_record_ok(consent_record):
            raise VoiceProviderError(
                "voice_consent_required",
                "reference voice consent record required (self_recorded|licensed)",
            )
        if out_format != "wav":
            raise VoiceProviderError("tts_adapter_unavailable", "only wav output supported")
        fd_src, src_path = tempfile.mkstemp(suffix=".wav")
        fd_ref, ref_path = tempfile.mkstemp(suffix=".wav")
        fd_out, out_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd_src)
        os.close(fd_ref)
        os.close(fd_out)
        try:
            pathlib.Path(src_path).write_bytes(source_audio)
            pathlib.Path(ref_path).write_bytes(reference_voice)
            try:
                import torch
                from openvoice import se_extractor
                from openvoice.api import ToneColorConverter
            except ImportError as e:  # pragma: no cover - 선택 설치
                raise VoiceProviderError(
                    "tts_adapter_unavailable", "openvoice import failed"
                ) from e
            try:
                converter = ToneColorConverter(f"{ckpt}/config.json", device=self.device)
                converter.load_ckpt(f"{ckpt}/checkpoint.pth")
                target_se, _ = se_extractor.get_se(ref_path, converter, vad=True)
                source_se = torch.load(
                    f"{ckpt}/ses/ko.pth", map_location="cpu" if self.device == "cpu" else None
                )
                kwargs: dict[str, Any] = {
                    "audio_src_path": src_path,
                    "src_se": source_se,
                    "tgt_se": target_se,
                    "output_path": out_path,
                }
                # 기본값(0.3)은 넘기지 않아 기존 호출·가짜 변환기와도 호환한다
                if abs(float(tau) - 0.3) > 1e-9:
                    kwargs["tau"] = float(tau)
                converter.convert(**kwargs)
                data = pathlib.Path(out_path).read_bytes()
            except Exception as e:  # noqa: BLE001 — 모델·파일 오류는 모두 변환 실패
                raise VoiceProviderError("tts_failed", type(e).__name__) from e
            if not data:
                raise VoiceProviderError("tts_failed", "empty converted audio")
            return data
        finally:
            for path in (src_path, ref_path, out_path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


class SileroVadAdapter:
    """Silero VAD (MIT) — 한국어 발화/비발화 구간 판단 전용. 전사(STT)는 하지 않는다.

    설치되어 있고 VOICE_VAD_BACKEND가 energy가 아니면 서버 VAD가 이걸 먼저 쓴다.
    모델이 없거나 실패하면 조용히 음량 VAD로 내려간다(가짜 발화 판정을 만들지 않음).
    """

    kind = "vad"
    name = "silero-vad"
    license = "MIT"
    module_name = "silero_vad"
    range = "발화/비발화 구간 판단(VAD) 전용 — 전사는 faster-whisper가 따로 함"

    @classmethod
    def is_installed(cls) -> bool:
        return _installed(cls.module_name)

    @classmethod
    def status(cls) -> AdapterStatus:
        installed = cls.is_installed()
        return AdapterStatus(
            kind="vad",
            name=cls.name,
            license=cls.license,
            installed=installed,
            available=installed,
            candidate=not installed,
            reason="" if installed else "silero_vad not installed (음량 VAD로 대체)",
            range=cls.range,
        )

    def __init__(self, *, threshold: float = 0.5) -> None:
        self.threshold = threshold
        self._model = None

    def _load(self):
        with _LOCK:
            if self._model is None:
                from silero_vad import load_silero_vad

                self._model = load_silero_vad()
        return self._model

    @staticmethod
    def _pcm16k(wav_bytes: bytes) -> list[float]:
        with wave.open(io.BytesIO(wav_bytes), "rb") as w:
            if w.getsampwidth() != 2:
                raise ValueError("pcm16 only")
            rate, channels = w.getframerate(), w.getnchannels()
            raw = w.readframes(w.getnframes())
        import array

        samples = array.array("h")
        samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
        if channels == 2:
            samples = array.array("h", samples[::2])
        if rate <= 0:
            raise ValueError("bad rate")
        step = max(1, round(rate / 16000))
        dec = [s / 32768.0 for s in samples[::step]]
        return dec

    def speech_probability(self, wav_bytes: bytes) -> float:
        if not self.is_installed():
            raise VoiceProviderError("stt_adapter_unavailable", "silero_vad not installed")
        try:
            import torch

            samples = self._pcm16k(wav_bytes)
            model = self._load()
            # Silero VAD는 32ms 고정 창(16kHz 512샘플)만 받는다. 통째로 넣으면
            # "Provided number of samples is … Supported values: 512" 로 매번 실패한다(실측).
            chunk = 512
            if not samples:
                return 0.0
            if hasattr(model, "reset_states"):
                model.reset_states()
            probs: list[float] = []
            for start in range(0, len(samples), chunk):
                piece = samples[start : start + chunk]
                if len(piece) < chunk:
                    piece = piece + [0.0] * (chunk - len(piece))
                tensor = torch.tensor(piece, dtype=torch.float32)
                score = model(tensor, 16000)
                probs.append(float(score.item() if hasattr(score, "item") else score))
            return max(probs)
        except VoiceProviderError:
            raise
        except Exception as e:  # noqa: BLE001
            raise VoiceProviderError("stt_failed", type(e).__name__) from e

    def is_speech(self, wav_bytes: bytes, threshold: float | None = None) -> bool:
        return self.speech_probability(wav_bytes) >= (threshold or self.threshold)


ADAPTERS: dict[str, type] = {
    "faster_whisper": FasterWhisperAdapter,
    "melotts": MeloTTSAdapter,
    "openvoice": OpenVoiceAdapter,
    "silero_vad": SileroVadAdapter,
}


def adapter_catalog() -> list[dict]:
    """후보 어댑터 4종의 설치·사용 가능 상태. 화면·문서가 같은 값을 본다."""
    return [
        FasterWhisperAdapter.status().as_dict(),
        MeloTTSAdapter.status().as_dict(),
        OpenVoiceAdapter.status().as_dict(),
        SileroVadAdapter.status().as_dict(),
    ]
