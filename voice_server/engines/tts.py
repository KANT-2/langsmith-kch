"""TTS: MeloTTS 한국어(KR) — 글자 → WAV(PCM16).

- MeloTTS는 Hugging Face ``myshell-ai/MeloTTS-Korean`` 가중치를 처음 로드할 때 내려받는다.
- 모델 로드(약 1.3GB RAM 실측)와 합성이 끝나면 임시 wav는 바로 지운다(원본 음성 미보관).
- 라이브러리가 없거나 로드·합성이 실패하면 ``EngineError`` — 무음·가짜 오디오로 대체하지 않는다.
  (합성 중 프로세스가 OOM SIGABRT로 죽는 경우는 잡을 수 없다. 모델 로드 전에 메모리 한도를
  확인해 ``status.oom_risk``로 알리고, README·보고서에 최소 사양을 적는다.)
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import sys
import tempfile
import threading
import time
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


class MeloTTSKrEngine:
    name = "melotts-kr"

    def __init__(
        self,
        *,
        device: str = "cpu",
        speed: float = 1.0,
        cache_dir: str | pathlib.Path | None = None,
    ) -> None:
        self.device = device
        self.speed = float(speed)
        self.cache_dir = str(cache_dir) if cache_dir else None
        self._tts = None
        self._speaker = None
        self._lock = threading.Lock()
        self.load_ms: float | None = None
        self.loaded_at: float | None = None
        self.load_rss_mb: float | None = None
        self.last_error: str | None = None
        self.last_stats: dict[str, Any] = {}

    @staticmethod
    def installed() -> bool:
        return _installed("melo")

    @property
    def loaded(self) -> bool:
        return self._tts is not None

    def load(self) -> None:
        if self._tts is not None:
            return
        if not self.installed():
            raise EngineError(
                "tts_unavailable",
                "MeloTTS가 설치되어 있지 않아요",
                status_code=503,
                stage="tts",
                engine=self.name,
            )
        with self._lock:
            if self._tts is not None:
                return
            started = time.perf_counter()
            try:
                from melo.api import TTS

                tts = TTS(language="KR", device=self.device)
                speaker = tts.hps.data.spk2id["KR"]
            except Exception as e:  # noqa: BLE001 — 다운로드·CUDA 오류 포함
                self.last_error = f"{type(e).__name__}: {str(e)[:200]}"
                raise EngineError(
                    "tts_load_failed",
                    f"한국어 음성 모델을 불러오지 못했어요 ({type(e).__name__})",
                    status_code=503,
                    stage="tts",
                    engine=self.name,
                    extra={"error": self.last_error},
                ) from e
            self._tts, self._speaker = tts, speaker
            self.load_ms = round((time.perf_counter() - started) * 1000.0, 1)
            self.loaded_at = time.time()
            self.load_rss_mb = rss_mb()

    def synthesize(self, text: str, *, speed: float | None = None) -> dict[str, Any]:
        """글자 → (wav bytes, 합성 통계). 실패는 EngineError."""
        clean = (text or "").strip()
        if not clean:
            raise EngineError("empty_text", "읽을 문장이 비어 있어요", status_code=422, stage="tts")
        self.load()
        use_speed = float(speed if speed is not None else self.speed)
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        started = time.perf_counter()
        try:
            self._tts.tts_to_file(clean[:1000], self._speaker, path, speed=use_speed)
            with open(path, "rb") as fh:
                audio = fh.read()
        except Exception as e:  # noqa: BLE001
            message = str(e)[:200]
            oom = isinstance(e, MemoryError) or "memory allocation" in message.lower()
            self.last_error = f"{type(e).__name__}: {message}"
            raise EngineError(
                "tts_failed",
                f"음성을 만들지 못했어요 ({type(e).__name__})",
                status_code=507 if oom else 500,
                stage="tts",
                engine=self.name,
                oom_hint=oom,
                extra={"error": self.last_error},
            ) from e
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if not audio:
            raise EngineError(
                "tts_failed",
                "합성된 오디오가 비어 있어요",
                status_code=502,
                stage="tts",
                engine=self.name,
            )
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        stats = {
            "synth_ms": elapsed_ms,
            "rss_mb": rss_mb(),
            "speed": round(use_speed, 3),
            "size_bytes": len(audio),
        }
        self.last_stats = stats
        return {"audio": audio, "content_type": "audio/wav", **stats}

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "installed": self.installed(),
            "loaded": self.loaded,
            "device": self.device,
            "load_ms": self.load_ms,
            "loaded_at": self.loaded_at,
            "load_rss_mb": self.load_rss_mb,
            "last_error": self.last_error,
            "last_stats": dict(self.last_stats),
        }
