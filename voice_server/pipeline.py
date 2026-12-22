"""합성 파이프라인 — MeloTTS KR 합성 → (선택) OpenVoice V2 톤 변환 → 스트리밍/응답.

복구 순서(정직 분리):
1. OpenVoice V2가 없거나 기준 음성(동의)이 없거나 변환 실패·타임아웃 → **MeloTTS 원본**을 그대로
   쓴다 (응답의 ``engine="melotts"`` · ``openvoice.applied=false`` · ``warning``에 이유).
2. MeloTTS가 아예 실패(503/5xx) → 호출자(백엔드)가 502로 받고 화면은 **브라우저 TTS**로 내려간다.
3. 브라우저 TTS도 없으면 **텍스트**만 보여 준다.
어느 단계에서도 유료 OpenAI 음성 API로 자동 전환하지 않는다.
"""

from __future__ import annotations

import io
import re
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from .config import normalize_openvoice_mode
from .engines import MeloTTSKrEngine, OpenVoiceEngine
from .limits import rss_mb
from .profiles import VoiceProfile
from .profiles import resolve as resolve_profile_key
from .voices import ReferenceVoiceStore

RECOVERY_CHAIN = ("melotts", "browser_tts", "text")
BACKEND_FALLBACK_CHAIN = ("browser_tts", "text")

_SENTENCE_END = re.compile(r"(?<=[.!?。！？])(?!\d)\s*|\n+")


@dataclass(frozen=True)
class ResolvedProfile:
    key: str
    requested: str | None
    profile: VoiceProfile
    speed: float
    tau: float
    pitch: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.profile.key,
            "emotion": self.profile.emotion,
            "alias": self.profile.emotion if self.requested == self.profile.emotion else self.key,
            "requested": self.requested,
            "speed": round(self.speed, 3),
            "tau": round(self.tau, 3),
            "pitch": round(self.pitch, 3),
            "style": self.profile.style,
            "description": self.profile.description,
        }


def resolve_profile(
    *,
    profile: str | None = None,
    emotion: str | None = None,
    style: str | None = None,
    default: str = "calm",
    speed: float | None = None,
    tau: float | None = None,
) -> ResolvedProfile:
    """프리셋 + 요청별 speed/tau 덮어쓰기. 모르는 이름은 ValueError."""
    key, requested = resolve_profile_key(
        profile=profile, emotion=emotion, style=style, default=default
    )
    from .profiles import PROFILES

    preset = PROFILES[key]
    return ResolvedProfile(
        key=key,
        requested=requested,
        profile=preset,
        speed=float(preset.speed if speed is None else speed),
        tau=float(preset.tau if tau is None else tau),
        pitch=float(preset.pitch),
    )


def wav_info(data: bytes) -> tuple[int, float]:
    """WAV 바이트 → (sample_rate, duration_s). 읽지 못하면 (22050, 추정값)."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate = w.getframerate()
            frames = w.getnframes()
            if rate > 0:
                return rate, round(frames / float(rate), 2)
    except (wave.Error, EOFError):
        pass
    return 22050, round(len(data) / 44100.0, 2)


def split_sentences(text: str, *, max_chars: int = 140, max_chunks: int = 12) -> list[str]:
    """글을 문장 단위로 나눈다. 긴 문장은 쉼표·공백에서 자르고, 많으면 마지막에 합친다."""
    clean = (text or "").strip()
    if not clean:
        return []
    parts = [p.strip() for p in _SENTENCE_END.split(clean) if p.strip()]
    chunks: list[str] = []
    for part in parts:
        while len(part) > max_chars:
            cut = max(part.rfind(",", 0, max_chars), part.rfind(" ", 0, max_chars))
            cut = max_chars if cut <= 0 else cut + 1
            chunks.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            chunks.append(part[:max_chars])
    if len(chunks) > max_chunks:
        head = chunks[: max_chunks - 1]
        tail = " ".join(chunks[max_chunks - 1 :])[:max_chars]
        chunks = [*head, tail]
    return [c for c in chunks if c]


def _convert_with_timeout(
    fn, timeout_s: float, *, source_audio: bytes, reference_audio: bytes, tau: float
) -> bytes:
    """OpenVoice 변환에 최대 시간을 건다. 넘기면 TimeoutError(builtins)를 던진다."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="openvoice-convert")
    future = executor.submit(fn, source_audio, reference_audio, tau=tau)
    try:
        return future.result(timeout=max(0.01, float(timeout_s)))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


class Synthesizer:
    """``/v1/synthesize`` · ``/v1/synthesize/stream``이 함께 쓰는 합성 창구."""

    def __init__(
        self,
        tts: MeloTTSKrEngine | Any,
        openvoice: OpenVoiceEngine | Any,
        voices: ReferenceVoiceStore,
        *,
        openvoice_enabled: str = "auto",
        openvoice_timeout_s: float = 30.0,
    ) -> None:
        self.tts = tts
        self.openvoice = openvoice
        self.voices = voices
        self.openvoice_enabled = normalize_openvoice_mode(openvoice_enabled)
        self.openvoice_timeout_s = float(openvoice_timeout_s)

    def load_openvoice(self) -> None:
        self.openvoice.load()

    def synthesize(
        self,
        text: str,
        *,
        resolved: ResolvedProfile,
        reference_voice_id: str | None = None,
        openvoice_mode: str | None = None,
    ) -> dict[str, Any]:
        """MeloTTS → (가능하면) OpenVoice V2. OpenVoice 실패·타임아웃은 MeloTTS 원본으로 폴백."""
        started = time.perf_counter()
        melo = self.tts.synthesize(text, speed=resolved.speed)
        audio: bytes = melo["audio"]
        steps: list[dict[str, Any]] = [
            {
                "step": "melotts",
                "ok": True,
                "engine": "melotts-kr",
                "speed": round(resolved.speed, 3),
                "synth_ms": melo.get("synth_ms"),
            }
        ]
        mode = normalize_openvoice_mode(openvoice_mode or self.openvoice_enabled)
        ov: dict[str, Any] = {
            "mode": mode,
            "requested": mode != "false",
            "applied": False,
            "reason": "disabled",
            "tau": round(resolved.tau, 3),
            "reference_voice_id": None,
        }
        warning: str | None = None
        engine = "melotts"

        if mode != "false":
            ref, ref_reason = self._pick_reference(reference_voice_id)
            if ref is None:
                ov["reason"] = ref_reason
                if ref_reason == "reference_not_registered_or_consent_invalid":
                    warning = f"openvoice_fallback:melotts ({ref_reason})"
                    steps.append({"step": "openvoice", "ok": False, "reason": ref_reason})
            else:
                ov["reference_voice_id"] = ref.voice_id
                missing = None
                status_fn = getattr(self.openvoice, "status", None)
                if callable(status_fn):
                    missing = status_fn().get("missing_reason")
                installed_fn = getattr(self.openvoice, "installed", None)
                if callable(installed_fn) and not installed_fn():
                    reason = f"openvoice_unavailable:{missing or 'not_installed'}"
                    ov["reason"] = reason
                    warning = f"openvoice_fallback:melotts ({reason})"
                    steps.append({"step": "openvoice", "ok": False, "reason": reason})
                else:
                    try:
                        converted = _convert_with_timeout(
                            self.openvoice.convert,
                            self.openvoice_timeout_s,
                            source_audio=audio,
                            reference_audio=ref.audio,
                            tau=resolved.tau,
                        )
                        if not converted:
                            raise ValueError("empty converted audio")
                        audio = converted
                        engine = "melotts+openvoice"
                        ov["applied"] = True
                        ov["reason"] = "applied"
                        steps.append({"step": "openvoice", "ok": True, "engine": "openvoice-v2"})
                    except TimeoutError:
                        reason = f"timeout>{self.openvoice_timeout_s:g}s"
                        ov["reason"] = f"timeout:{self.openvoice_timeout_s:g}s"
                        warning = f"openvoice_fallback:melotts ({reason})"
                        steps.append({"step": "openvoice", "ok": False, "reason": ov["reason"]})
                    except Exception as e:  # noqa: BLE001 — 변환 실패는 MeloTTS 원본으로
                        code = getattr(e, "code", None) or type(e).__name__
                        ov["reason"] = f"conversion_failed:{code}"
                        warning = f"openvoice_fallback:melotts ({ov['reason']})"
                        steps.append({"step": "openvoice", "ok": False, "reason": ov["reason"]})

        sample_rate, duration_s = wav_info(audio)
        return {
            "audio": audio,
            "content_type": "audio/wav",
            "provider": "voice_server",
            "engine": engine,
            "engine_chain": [s["step"] for s in steps if s.get("ok")]
            + [s["step"] for s in steps if not s.get("ok")],
            "steps": steps,
            "fallback_chain": list(RECOVERY_CHAIN),
            "voice_profile": resolved.as_dict(),
            "openvoice": ov,
            "warning": warning,
            "duration_s": duration_s,
            "sample_rate": sample_rate,
            "total_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "rss_mb": rss_mb(),
        }

    def _pick_reference(self, reference_voice_id: str | None):
        """기준 음성 고르기 → (ReferenceVoice | None, 이유)."""
        if reference_voice_id:
            ref = self.voices.get(reference_voice_id)
            if ref is None:
                return None, "reference_not_registered_or_consent_invalid"
            return ref, "ok"
        ids = self.voices.ids()
        if not ids:
            return None, "no_reference_voice"
        if len(ids) == 1:
            ref = self.voices.get(ids[0])
            if ref is None:
                return None, "reference_not_registered_or_consent_invalid"
            return ref, "ok"
        return None, "reference_voice_id_required"
