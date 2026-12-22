"""0원 대체 TTS — ``edge-tts`` (비공식 Microsoft Edge 읽어주기 Neural 한국어 음성).

- **추가 비용 0원**: API 키·계정·결제가 없고 공개 NuGet 없이 pip 패키지 ``edge-tts``만 쓰면 된다.
- **비공식**: Microsoft Edge 브라우저의 읽어주기(Read Aloud) 인터넷 서비스를 그대로 부르는 방식이다.
  공식 API 약관·보증이 없고, 언제든 막히거나 음성이 바뀔 수 있다. 해커톤 데모·개인 사용에는
  쓸 수 있지만 **상업 배포의 기본 음성으로 쓰지 않는다** (기본 꺼짐 · 선택 폴백).
- 오프라인에서는 동작하지 않는다(인터넷 443 포트로 Microsoft 서버에 접속). MeloTTS처럼 내 PC
  안에서만 도는 엔진이 아니다.
- 출력은 MP3(24kHz mono, 보통 48kbps)다. ``content_type="audio/mpeg"``.
- 이 모듈은 **선택적 0원 폴백**으로만 쓴다. ``voice_server`` 기본 ``/v1/*`` 파이프라인은
  건드리지 않고, HF 무료 Gradio 앱(``gradio_app.py``)에서 ``EDGE_TTS_FALLBACK=true``일 때만
  MeloTTS 실패 뒤에 부른다.
  유료 OpenAI 음성 API로 바꾸는 경로는 어디에도 없다.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any

from ..errors import EngineError
from ..limits import rss_mb

# 프로필 → 한국어 Neural 음성. 같은 음성에 rate/pitch를 프로필 속도로 맞춘다.
PROFILE_VOICES: dict[str, str] = {
    "calm": "ko-KR-SunHiNeural",
    "warm": "ko-KR-SunHiNeural",
    "urgent": "ko-KR-SunHiNeural",
    "thinking": "ko-KR-InJoonNeural",
}
DEFAULT_VOICE = "ko-KR-SunHiNeural"
DEFAULT_PITCH = "+0Hz"
DEFAULT_SAMPLE_RATE = 24000
UNOFFICIAL_NOTE = "비공식(Edge 읽어주기 서비스) · 인터넷 필요 · 상업 배포 기본 음성 아님 · 0원"
EDGE_FALLBACK_NOTE = UNOFFICIAL_NOTE


def _installed(module_name: str) -> bool:
    if module_name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def rate_from_speed(speed: float | None) -> str:
    """합성 속도 배율(1.0 = 기본) → edge-tts ``rate`` 문자열(±%, -50~+100)."""
    try:
        value = float(speed if speed is not None else 1.0)
    except (TypeError, ValueError):
        value = 1.0
    pct = int(round((value - 1.0) * 100.0))
    pct = max(-50, min(100, pct))
    return f"{pct:+d}%"


def pitch_from_hint(pitch: float | None) -> str:
    """반음 힌트(±0.04 등) → edge-tts ``pitch`` 문자열. 0.01 = +1Hz 정도로만 반영한다."""
    try:
        value = float(pitch if pitch is not None else 0.0)
    except (TypeError, ValueError):
        value = 0.0
    hz = int(round(value * 100.0))
    hz = max(-50, min(50, hz))
    return f"{hz:+d}Hz"


class EdgeTTSEngine:
    name = "edge-tts"

    def __init__(
        self,
        *,
        voice: str | None = None,
        communicate_factory: Callable[..., Any] | None = None,
        runner: Callable[[Awaitable[Any]], Any] | None = None,
    ) -> None:
        self.voice = (voice or "").strip() or None
        self._communicate_factory = communicate_factory
        self._runner = runner or asyncio.run
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self.last_stats: dict[str, Any] = {}
        self.synth_calls = 0

    @staticmethod
    def installed() -> bool:
        return _installed("edge_tts")

    @property
    def loaded(self) -> bool:
        # 모델을 메모리에 올리지 않는다(매 요청 인터넷 스트림). 설치만 돼 있으면 준비된 것으로 본다.
        return self.installed()

    def resolve_voice(self, *, profile: str | None = None, voice: str | None = None) -> str:
        explicit = (voice or self.voice or "").strip()
        if explicit:
            return explicit
        key = (profile or "calm").strip().lower()
        return PROFILE_VOICES.get(key, DEFAULT_VOICE)

    def _factory(self):
        if self._communicate_factory is not None:
            return self._communicate_factory
        import edge_tts

        return edge_tts.Communicate

    def synthesize(
        self,
        text: str,
        *,
        speed: float | None = None,
        pitch: float | None = None,
        profile: str | None = None,
        voice: str | None = None,
    ) -> dict[str, Any]:
        """글자 → MP3 bytes. 실패는 ``EngineError``(가짜 오디오로 대체하지 않는다)."""
        clean = (text or "").strip()
        if not clean:
            raise EngineError(
                "empty_text",
                "읽을 문장이 비어 있어요",
                status_code=422,
                stage="tts",
                engine=self.name,
            )
        if self._communicate_factory is None and not self.installed():
            raise EngineError(
                "tts_unavailable",
                "edge-tts가 설치되어 있지 않아요",
                status_code=503,
                stage="tts",
                engine=self.name,
            )
        use_voice = self.resolve_voice(profile=profile, voice=voice)
        rate = rate_from_speed(speed)
        pitch_s = pitch_from_hint(pitch)
        started = time.perf_counter()
        try:
            factory = self._factory()
            communicate = factory(clean[:1000], use_voice, rate=rate, pitch=pitch_s)
            audio = self._runner(self._collect(communicate))
        except Exception as e:  # noqa: BLE001 — 네트워크·패키지 오류 모두 EngineError
            message = str(e)[:200]
            self.last_error = f"{type(e).__name__}: {message}"
            raise EngineError(
                "tts_failed",
                f"0원 대체 음성을 만들지 못했어요 ({type(e).__name__})",
                status_code=502,
                stage="tts",
                engine=self.name,
                extra={"error": self.last_error, "unofficial": True},
            ) from e
        if not audio:
            raise EngineError(
                "tts_failed",
                "대체 음성이 비어 있어요",
                status_code=502,
                stage="tts",
                engine=self.name,
            )
        with self._lock:
            self.synth_calls += 1
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        stats = {
            "synth_ms": elapsed_ms,
            "rss_mb": rss_mb(),
            "speed": round(float(speed if speed is not None else 1.0), 3),
            "rate": rate,
            "pitch": pitch_s,
            "voice": use_voice,
            "size_bytes": len(audio),
            "content_type": "audio/mpeg",
            "sample_rate": DEFAULT_SAMPLE_RATE,
        }
        self.last_stats = stats
        return {"audio": audio, **stats}

    @staticmethod
    async def _collect(communicate: Any) -> bytes:
        """``Communicate.stream()``의 audio 청크를 모아 bytes로 돌려준다."""
        buf = bytearray()
        async for chunk in communicate.stream():
            if not isinstance(chunk, dict):
                continue
            if chunk.get("type") == "audio" and chunk.get("data"):
                buf.extend(chunk["data"])
        return bytes(buf)

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "installed": self.installed(),
            "loaded": self.loaded,
            "voice": self.voice or DEFAULT_VOICE,
            "unofficial": True,
            "network_required": True,
            "cost_krw": 0,
            "note": UNOFFICIAL_NOTE,
            "last_error": self.last_error,
            "last_stats": dict(self.last_stats),
            "synth_calls": self.synth_calls,
        }
