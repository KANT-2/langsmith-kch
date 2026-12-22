"""STT: Silero VAD 무음 게이트 + faster-whisper (CTranslate2).

- 게이트는 WAV(PCM16)만 판정한다. 무음이면 faster-whisper를 부르지 않고 ``transcript=""``로
  돌려준다(환각·헛호출 방지). Silero가 없거나 실패하면 음량 RMS VAD로 내려가고 ``backend``에
  실제로 쓴 방식을 남긴다. WAV가 아니면 판정하지 않고 통과시킨다(whisper ``vad_filter=True``).
- 모델·torch는 import 시점이 아니라 첫 로드 때 가져온다(백엔드 테스트가 가짜 모듈로 검증 가능).
- 무거운 라이브러리가 없으면 ``EngineError("stt_unavailable", 503)`` — 가짜 전사로 대체하지 않는다.
"""

from __future__ import annotations

import array
import importlib.util
import io
import math
import pathlib
import sys
import threading
import time
import wave
from typing import Any

from ..errors import EngineError
from ..limits import rss_mb


def _installed(module_name: str) -> bool:
    if module_name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def _wav_pcm16k_mono(data: bytes) -> tuple[list[float], int]:
    """WAV 바이트 → 16kHz 모노 float(-1..1) 목록과 원래 sample rate. PCM16 아니면 ValueError."""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() not in (1, 2):
            raise ValueError("pcm16 only")
        rate = w.getframerate()
        channels = w.getnchannels()
        raw = w.readframes(w.getnframes())
    if rate <= 0 or not raw:
        return [], rate
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if channels == 2:
        samples = array.array("h", samples[::2])
    step = max(1, round(rate / 16000))
    return [s / 32768.0 for s in samples[::step]], rate


def _energy_rms(wav_bytes: bytes, *, min_speech_ms: int = 120) -> dict[str, Any]:
    """외부 패키지 없는 음량 VAD(프레임 30ms, RMS 350)."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() not in (1, 2):
                return {"checked": False, "speech": None, "reason": "unsupported_pcm_format"}
            rate = w.getframerate()
            channels = w.getnchannels()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return {"checked": False, "speech": None, "reason": "unsupported_container"}
    if rate <= 0 or not raw:
        return {"checked": False, "speech": None, "reason": "empty_audio"}
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if channels == 2:
        samples = array.array("h", samples[::2])
    frame_len = max(1, int(rate * 30 / 1000))
    levels: list[float] = []
    for i in range(0, len(samples), frame_len):
        frame = samples[i : i + frame_len]
        if not frame:
            continue
        levels.append(math.sqrt(sum(float(s) * float(s) for s in frame) / len(frame)))
    active = [lv >= 350.0 for lv in levels]
    max_gap = 10  # 300ms / 30ms
    speech_frames, run, gap = 0, 0, 0
    for is_active in active:
        if is_active:
            run += gap + 1 if run else 1
            gap = 0
        elif run:
            gap += 1
            if gap > max_gap:
                speech_frames = max(speech_frames, run)
                run, gap = 0, 0
    speech_frames = max(speech_frames, run)
    speech_ms = speech_frames * 30
    speech = speech_ms >= max(0, int(min_speech_ms))
    return {
        "checked": True,
        "speech": speech,
        "reason": "speech_detected" if speech else "no_speech",
        "backend": "energy_rms",
        "probability": None,
        "frames": len(levels),
        "speech_ms": speech_ms,
        "peak_rms": round(max(levels) if levels else 0.0, 2),
    }


class SileroVadGate:
    """Silero VAD(32ms 512샘플 창) 무음 게이트. 실패하면 음량 VAD로 솔직하게 내려간다."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        threshold: float = 0.5,
        min_speech_ms: int = 120,
        backend: str = "auto",
    ) -> None:
        self.enabled = bool(enabled)
        self.threshold = float(threshold)
        self.min_speech_ms = int(min_speech_ms)
        self.backend = (backend or "auto").strip().lower()
        self._model = None
        self._lock = threading.Lock()
        self.last_error: str | None = None

    @staticmethod
    def silero_installed() -> bool:
        return _installed("silero_vad")

    def _load(self):
        with self._lock:
            if self._model is None:
                from silero_vad import load_silero_vad

                self._model = load_silero_vad()
        return self._model

    def _silero_probability(self, wav_bytes: bytes) -> float | None:
        try:
            import torch

            samples, _rate = _wav_pcm16k_mono(wav_bytes)
            if not samples:
                return 0.0
            model = self._load()
            window = 512  # Silero는 16kHz 512샘플(32ms) 창만 받는다
            if hasattr(model, "reset_states"):
                model.reset_states()
            probs: list[float] = []
            for start in range(0, len(samples), window):
                piece = samples[start : start + window]
                if len(piece) < window:
                    piece = piece + [0.0] * (window - len(piece))
                tensor = torch.tensor(piece, dtype=torch.float32)
                score = model(tensor, 16000)
                probs.append(float(score.item() if hasattr(score, "item") else score))
            return max(probs) if probs else 0.0
        except Exception as e:  # noqa: BLE001 — 모델·torch 오류는 음량 VAD로 내려간다
            self.last_error = type(e).__name__
            return None

    def analyze(self, wav_bytes: bytes) -> dict[str, Any]:
        """발화 여부 판정. WAV가 아니면 ``checked=False``(게이트 통과)."""
        if not self.enabled or self.backend == "energy":
            energy = _energy_rms(wav_bytes, min_speech_ms=self.min_speech_ms)
            if self.backend == "energy":
                return energy
            return {"checked": False, "speech": None, "reason": "disabled", "backend": "disabled"}
        if self.silero_installed():
            prob = self._silero_probability(wav_bytes)
            if prob is not None:
                speech = prob >= self.threshold
                energy = _energy_rms(wav_bytes, min_speech_ms=self.min_speech_ms)
                return {
                    "checked": True,
                    "speech": speech,
                    "reason": "speech_detected" if speech else "no_speech",
                    "backend": "silero_vad",
                    "probability": round(prob, 4),
                    "frames": energy.get("frames", 0),
                    "speech_ms": energy.get("speech_ms", 0),
                    "peak_rms": energy.get("peak_rms", 0.0),
                }
        return _energy_rms(wav_bytes, min_speech_ms=self.min_speech_ms)

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "backend": "silero_vad"
            if self.silero_installed() and self.backend != "energy"
            else "energy_rms",
            "silero_installed": self.silero_installed(),
            "threshold": self.threshold,
            "min_speech_ms": self.min_speech_ms,
            "loaded": self._model is not None,
            "last_error": self.last_error,
        }


class FasterWhisperEngine:
    """faster-whisper(CTranslate2). CPU int8 / CUDA float16."""

    name = "faster-whisper"

    def __init__(
        self,
        *,
        model: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: str | pathlib.Path | None = None,
        language: str = "ko",
        beam_size: int = 1,
    ) -> None:
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.download_root = str(
            download_root or pathlib.Path.home() / ".cache" / "ttedon-voice" / "whisper"
        )
        self.language = language
        self.beam_size = int(beam_size)
        self._model = None
        self._lock = threading.Lock()
        self.loaded_at: float | None = None
        self.load_ms: float | None = None
        self.last_error: str | None = None
        self.last_stats: dict[str, Any] = {}

    @staticmethod
    def installed() -> bool:
        return _installed("faster_whisper")

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """모델 로드(콜드 스타트). 패키지·가중치가 없으면 EngineError."""
        if self._model is not None:
            return
        if not self.installed():
            raise EngineError(
                "stt_unavailable",
                "faster_whisper가 설치되어 있지 않아요",
                status_code=503,
                stage="stt",
                engine=self.name,
            )
        with self._lock:
            if self._model is not None:
                return
            started = time.perf_counter()
            try:
                from faster_whisper import WhisperModel

                pathlib.Path(self.download_root).mkdir(parents=True, exist_ok=True)
                self._model = WhisperModel(
                    self.model_name,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=self.download_root,
                )
            except Exception as e:  # noqa: BLE001 — 다운로드 실패·CUDA 오류 포함
                self.last_error = f"{type(e).__name__}: {str(e)[:200]}"
                raise EngineError(
                    "stt_load_failed",
                    f"음성 인식 모델을 불러오지 못했어요 ({type(e).__name__})",
                    status_code=503,
                    stage="stt",
                    engine=self.name,
                    extra={"error": self.last_error},
                ) from e
            self.load_ms = round((time.perf_counter() - started) * 1000.0, 1)
            self.loaded_at = time.time()

    def transcribe(self, data: bytes, *, language: str | None = None) -> dict[str, Any]:
        """WAV·webm 등 오디오 바이트 → 전사 텍스트. 실패는 EngineError."""
        self.load()
        started = time.perf_counter()
        lang = (language or self.language or "ko").strip()[:8] or "ko"
        try:
            segments, info = self._model.transcribe(
                io.BytesIO(data),
                language=lang,
                vad_filter=True,
                beam_size=self.beam_size,
            )
            text = "".join(getattr(seg, "text", "") or "" for seg in segments).strip()
        except Exception as e:  # noqa: BLE001
            message = str(e)[:200]
            oom = isinstance(e, MemoryError) or "memory allocation" in message.lower()
            self.last_error = f"{type(e).__name__}: {message}"
            raise EngineError(
                "stt_failed",
                f"음성을 글자로 바꾸지 못했어요 ({type(e).__name__})",
                status_code=500 if not oom else 507,
                stage="stt",
                engine=self.name,
                oom_hint=oom,
                extra={"error": self.last_error},
            ) from e
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        self.last_stats = {"transcribe_ms": elapsed_ms, "rss_mb": rss_mb()}
        return {
            "transcript": text,
            "duration_s": round(duration, 2),
            "language": getattr(info, "language", None) or lang,
            "model": self.model_name,
            "transcribe_ms": elapsed_ms,
        }

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "installed": self.installed(),
            "loaded": self.loaded,
            "model": self.model_name,
            "device": self.device,
            "compute_type": self.compute_type,
            "download_root": self.download_root,
            "load_ms": self.load_ms,
            "loaded_at": self.loaded_at,
            "last_error": self.last_error,
            "last_stats": dict(self.last_stats),
        }


class SttService:
    """VAD 게이트 + faster-whisper를 한 창구로 묶는다 (``/v1/transcribe``)."""

    def __init__(self, whisper: FasterWhisperEngine, vad: SileroVadGate | None = None) -> None:
        self.whisper = whisper
        self.vad = vad or SileroVadGate()

    def load(self) -> None:
        self.whisper.load()

    @property
    def loaded(self) -> bool:
        return self.whisper.loaded

    def vad_gate(self, data: bytes) -> dict[str, Any]:
        try:
            return self.vad.analyze(data)
        except Exception as e:  # noqa: BLE001 — 게이트 오류는 통과(정직하게 기록)
            return {"checked": False, "speech": None, "reason": f"vad_error:{type(e).__name__}"}

    def transcribe(self, data: bytes, *, language: str | None = None) -> dict[str, Any]:
        return self.whisper.transcribe(data, language=language)

    def status(self) -> dict[str, Any]:
        return {"whisper": self.whisper.status(), "vad": self.vad.status()}
