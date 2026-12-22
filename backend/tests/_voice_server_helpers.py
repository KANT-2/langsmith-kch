"""voice_server 테스트 공용 도구 — 독립 패키지 경로 · 합성 WAV · 가짜 엔진."""

from __future__ import annotations

import math
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from voice_server.config import VoiceServerConfig  # noqa: E402


def pcm16_wav(
    *, seconds: float = 0.6, rate: int = 16000, freq: float = 220.0, amp: float = 12000.0
) -> bytes:
    """PCM16 모노 WAV. freq=0이면 무음."""
    frames = int(rate * seconds)
    samples: list[int] = []
    for i in range(frames):
        value = 0 if freq <= 0 else int(amp * math.sin(2 * math.pi * freq * i / rate))
        samples.append(value)
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(pcm),
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        rate,
        rate * 2,
        2,
        16,
        b"data",
        len(pcm),
    )
    return header + pcm


def speech_wav(seconds: float = 0.6) -> bytes:
    return pcm16_wav(seconds=seconds, freq=220.0)


def silence_wav(seconds: float = 0.6) -> bytes:
    return pcm16_wav(seconds=seconds, freq=0.0)


def make_config(tmp_path: Path, **overrides: Any) -> VoiceServerConfig:
    base: dict[str, Any] = {
        "token": "",
        "cache_dir": str(tmp_path / "cache"),
        "reference_dir": str(tmp_path / "refs"),
        "preload_models": "none",
        "openvoice_enabled": "auto",
        "profile_default": "calm",
        "max_concurrency": 1,
        "max_queue": 4,
        "queue_timeout_s": 2.0,
        "request_timeout_s": 5.0,
        "openvoice_timeout_s": 0.5,
        "vad_enabled": True,
    }
    base.update(overrides)
    return VoiceServerConfig(**base)


class FakeStt:
    """SttService 계약(load · loaded · vad_gate · transcribe · status · whisper)."""

    def __init__(
        self,
        *,
        vad: dict | None = None,
        transcript: str = "안녕하세요 떼돈이에요",
        transcribe_error: Exception | None = None,
        load_event: threading.Event | None = None,
        load_error: Exception | None = None,
    ) -> None:
        self.vad = vad or {
            "checked": True,
            "speech": True,
            "reason": "speech_detected",
            "backend": "silero_vad",
            "probability": 0.98,
            "frames": 20,
            "speech_ms": 600,
        }
        self.transcript = transcript
        self.transcribe_error = transcribe_error
        self.load_event = load_event
        self.load_error = load_error
        self.vad_calls: list[bytes] = []
        self.transcribe_calls: list[dict] = []
        self._loaded = False
        self.whisper = _WhisperStub(self)

    def load(self) -> None:
        if self.load_error is not None:
            raise self.load_error
        if self.load_event is not None:
            self.load_event.wait(timeout=5)
        self._loaded = True

    @property
    def loaded(self) -> bool:
        return self._loaded

    def vad_gate(self, data: bytes) -> dict:
        self.vad_calls.append(data)
        return dict(self.vad)

    def transcribe(self, data: bytes, *, language: str | None = None) -> dict:
        self.transcribe_calls.append({"size": len(data), "language": language})
        if self.transcribe_error is not None:
            raise self.transcribe_error
        return {
            "transcript": self.transcript,
            "duration_s": 1.25,
            "language": language or "ko",
            "model": "small",
            "transcribe_ms": 12.5,
        }

    def status(self) -> dict:
        return self.whisper.status()


class _WhisperStub:
    def __init__(self, stt: FakeStt) -> None:
        self.model_name = "small"
        self._stt = stt

    def status(self) -> dict:
        return {
            "name": "faster-whisper",
            "installed": True,
            "loaded": self._stt.loaded,
            "model": self.model_name,
            "device": "cpu",
            "compute_type": "int8",
        }


class FakeTts:
    def __init__(
        self,
        *,
        audio: bytes | None = None,
        error: Exception | None = None,
        delay_s: float = 0.0,
        enter_event: threading.Event | None = None,
        release_event: threading.Event | None = None,
        load_event: threading.Event | None = None,
        load_error: Exception | None = None,
    ) -> None:
        self.audio = audio if audio is not None else pcm16_wav(seconds=0.4, freq=330.0)
        self.error = error
        self.delay_s = delay_s
        self.enter_event = enter_event
        self.release_event = release_event
        self.load_event = load_event
        self.load_error = load_error
        self.calls: list[dict] = []
        self._loaded = False

    def load(self) -> None:
        if self.load_error is not None:
            raise self.load_error
        if self.load_event is not None:
            self.load_event.wait(timeout=5)
        self._loaded = True

    @property
    def loaded(self) -> bool:
        return self._loaded

    def synthesize(self, text: str, *, speed: float | None = None) -> dict:
        self.calls.append({"text": text, "speed": speed})
        if self.enter_event is not None:
            self.enter_event.set()
        if self.release_event is not None:
            self.release_event.wait(timeout=5)
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.error is not None:
            raise self.error
        return {"audio": self.audio, "content_type": "audio/wav", "synth_ms": 5.0, "rss_mb": 10.0}

    def status(self) -> dict:
        return {
            "name": "melotts-kr",
            "installed": True,
            "loaded": self._loaded,
            "device": "cpu",
        }


class FakeOpenVoice:
    def __init__(
        self,
        *,
        converted: bytes | None = None,
        error: Exception | None = None,
        delay_s: float = 0.0,
        installed: bool = True,
        missing_reason: str | None = None,
        load_error: Exception | None = None,
    ) -> None:
        self.converted = converted if converted is not None else pcm16_wav(seconds=0.4, freq=550.0)
        self.error = error
        self.delay_s = delay_s
        self._installed = installed
        self.missing_reason = missing_reason
        self.load_error = load_error
        self.calls: list[dict] = []
        self._loaded = False

    def installed(self) -> bool:
        return self._installed

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        if self.load_error is not None:
            raise self.load_error
        self._loaded = True

    def convert(self, source_audio: bytes, reference_audio: bytes, *, tau: float = 0.3) -> bytes:
        self.calls.append({"src": len(source_audio), "ref": len(reference_audio), "tau": tau})
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.error is not None:
            raise self.error
        return self.converted

    def status(self) -> dict:
        return {
            "name": "openvoice-v2",
            "installed": self._installed,
            "loaded": self._loaded,
            "missing_reason": self.missing_reason
            or (None if self._installed else "openvoice_not_installed"),
        }


def register_reference(
    client, *, voice_id: str = "ttedon", wav: bytes | None = None, **fields: str
):
    """기준 음성 등록 요청을 만든다(기본은 동의·권한 4개 모두 채움)."""
    form: dict[str, str] = {
        "voice_id": voice_id,
        "consent_confirmed": "true",
        "owner": "고나경",
        "license": "self_recorded",
        "purpose": "떼돈 캐릭터 음성 안내(본인 녹음)",
    }
    form.update({k: str(v) for k, v in fields.items()})
    files = {"file": ("reference.wav", wav if wav is not None else speech_wav(1.0), "audio/wav")}
    return client.post("/v1/voices/reference", data=form, files=files)
