"""서버 쪽 음량 VAD — 발화가 없는 업로드를 구분한다 (외부 패키지 없음).

브라우저의 VAD(``frontend/lib/voice-agent.ts`` 음량 상태 기계)와 별개로, 서버는 WAV(PCM16)
업로드에서 프레임별 RMS를 재 발화 구간이 있는지 본다. faster-whisper의 ``vad_filter=True``는
모델 안에서 같은 역할을 하고, 이 모듈은 그 전에 "정말 발화인가"를 기록·시험할 수 있게 한다.

- 프레임 30ms, 문턱 RMS 350(16bit 기준), 발화 최소 120ms, 중간 침묵 300ms까지 한 발화로 묶는다
- WAV가 아니거나 PCM16이 아니면 판단하지 않는다 (speech=False가 아니라 reason=unsupported)
- 결과는 결정적이며 테스트용 합성 파형으로 검증한다. 실제 기기·마이크 환경은 실기기 확인 항목이다.
- Silero VAD(선택 설치, MIT)가 있으면 ``analyze_auto``가 그걸 먼저 쓴다. 없거나 실패하면
  음량 VAD로 내려가고 ``backend`` 필드에 실제로 쓴 방식을 남긴다 (가짜로 성공 표시하지 않음).
"""

from __future__ import annotations

import array
import io
import math
import os
import struct
import wave
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class VadConfig:
    threshold_rms: float = 350.0
    frame_ms: int = 30
    min_speech_ms: int = 120
    max_silence_ms: int = 300

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class VadResult:
    speech: bool
    supported: bool
    reason: str
    frames: int = 0
    speech_frames: int = 0
    peak_rms: float = 0.0
    active_ratio: float = 0.0
    speech_ms: int = 0
    backend: str = "energy_rms"
    speech_probability: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def _rms(samples: array.array) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(float(s) * float(s) for s in samples) / len(samples))


def analyze_wav(data: bytes, config: VadConfig | None = None) -> VadResult:
    cfg = config or VadConfig()
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() not in (1, 2):
                return VadResult(False, False, "unsupported_pcm_format")
            rate = w.getframerate()
            channels = w.getnchannels()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError, struct.error):
        return VadResult(False, False, "unsupported_container")
    if rate <= 0 or not raw:
        return VadResult(False, True, "empty_audio")

    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if channels == 2:
        samples = array.array("h", samples[::2])
    frame_len = max(1, int(rate * cfg.frame_ms / 1000))
    frames = [samples[i : i + frame_len] for i in range(0, len(samples), frame_len)]
    levels = [_rms(f) for f in frames]
    active = [lv >= cfg.threshold_rms for lv in levels]

    # 침묵 틈(max_silence_ms) 이하는 이어 붙여 발화 구간 길이를 잰다
    max_gap_frames = max(1, int(cfg.max_silence_ms / cfg.frame_ms))
    speech_frames = 0
    run = 0
    gap = 0
    for is_active in active:
        if is_active:
            run += gap + 1 if run else 1
            gap = 0
        elif run:
            gap += 1
            if gap > max_gap_frames:
                speech_frames = max(speech_frames, run)
                run, gap = 0, 0
    speech_frames = max(speech_frames, run)
    speech_ms = speech_frames * cfg.frame_ms
    peak = max(levels) if levels else 0.0
    active_ratio = round(sum(active) / len(active), 4) if active else 0.0
    has_speech = speech_ms >= cfg.min_speech_ms
    return VadResult(
        speech=has_speech,
        supported=True,
        reason="speech_detected" if has_speech else "no_speech",
        frames=len(frames),
        speech_frames=speech_frames,
        peak_rms=round(peak, 2),
        active_ratio=active_ratio,
        speech_ms=speech_ms,
        backend="energy_rms",
    )


def is_speech(data: bytes, config: VadConfig | None = None) -> bool:
    return analyze_wav(data, config).speech


def silero_enabled() -> bool:
    """VOICE_VAD_BACKEND: auto(기본·설치 시 Silero) · energy(항상 음량) · silero(있을 때만)."""
    return (os.environ.get("VOICE_VAD_BACKEND") or "auto").strip().lower() != "energy"


VAD_GATE_CHOICES = ("auto", "true", "false")


def gate_mode(value: str | None = None) -> str:
    """VOICE_VAD_GATE: auto(기본) · true · false. 모르는 값은 auto."""
    raw = (
        (value if value is not None else os.environ.get("VOICE_VAD_GATE") or "auto").strip().lower()
    )
    if raw in ("true", "1", "on", "yes"):
        return "true"
    if raw in ("false", "0", "off", "no"):
        return "false"
    return "auto"


def gate(
    data: bytes,
    *,
    mode: str | None = None,
    config: VadConfig | None = None,
    threshold: float = 0.5,
) -> VadResult | None:
    """/api/voice/transcribe의 stt 앞 VAD 게이트 판정.

    - ``false``: 게이트 안 함(None)
    - ``auto``(기본): Silero가 **실제로 판정했을 때만**(backend == silero_vad) 게이트.
      silero-vad 미설치·실패·WAV(PCM16) 아님 → None(그대로 통과, 기존 whisper vad_filter에 맡김)
    - ``true``: analyze_auto 판정을 그대로 게이트(Silero 없으면 음량 RMS, WAV 아님 → 통과)
    """
    choice = gate_mode(mode)
    if choice == "false":
        return None
    result = analyze_auto(data, config, threshold=threshold)
    if not result.supported:
        return None
    if choice == "auto" and result.backend != "silero_vad":
        return None
    return result


def analyze_auto(
    data: bytes, config: VadConfig | None = None, *, threshold: float = 0.5
) -> VadResult:
    """Silero VAD가 설치되어 있으면 그 판정을, 없거나 실패하면 음량 VAD 결과를 돌려준다."""
    energy = analyze_wav(data, config)
    if not silero_enabled():
        return energy
    from .adapters import SileroVadAdapter

    if not SileroVadAdapter.is_installed():
        return energy
    try:
        prob = SileroVadAdapter().speech_probability(data)
    except Exception:  # noqa: BLE001 — 모델 로딩 실패 등은 음량 VAD로 내려간다
        return energy
    speech = prob >= threshold
    return VadResult(
        speech=speech,
        supported=True,
        reason="speech_detected" if speech else "no_speech",
        frames=energy.frames,
        speech_frames=energy.speech_frames,
        peak_rms=energy.peak_rms,
        active_ratio=energy.active_ratio,
        speech_ms=energy.speech_ms,
        backend="silero_vad",
        speech_probability=round(prob, 4),
    )
