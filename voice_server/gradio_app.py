"""떼돈 v1.5 0원 무료 음성 — HF 무료 Gradio Space(PRO 없음) 앱.

기존 ``voice_server`` 핵심 엔진(``engines.stt`` · ``engines.tts`` · ``engines.openvoice`` ·
``voices`` · ``limits`` · ``profiles`` · ``pipeline`` · ``schemas``)을 **그대로 재사용**하고,
무료 Gradio Space에서 돌아가도록 다음만 얹는다.

- **추가 비용 0원**: 유료 GPU·유료 구독(HF PRO)·유료 음성 API를 쓰지 않고, 어떤 실패에서도
  유료 OpenAI 음성 API로 자동 전환하지 않는다. 사용자 API 키도 0개(모델은 공개 오픈소스).
- **지연 로딩**: 모델은 첫 요청 때 한 번만 불러온다(``LazyLoader``). 불러오는 동안·실패는
  ``/health``의 ``cold_start``에 그대로 남긴다.
- **메모리 최적화**: ``MemoryGuard`` — ``torch.set_num_threads(2)``, OMP/MKL 스레드 2,
  ``gc.collect()``, ``low_cpu_mem_usage=True``(그 인자를 받는 로더에만 전달), 동시 요청 1
  (``limits.ThreadGate``), ``HF_HOME`` 캐시 재사용(``config.apply_cache_env()``).
- **유휴 휴면 대응**: HF 무료 하드웨어는 약 48시간 무사용이면 잠든다. 첫 요청이 오면 자동으로
  깨어나며(콜드스타트) ``/health``가 ``status="cold_start"``·``idle_sleep.keep_alive_hint``로
  지금 상태를 정직하게 알려 준다(가짜 keep-alive 요청을 보내지 않는다).
- **엔드포인트**
  - 마운트된 FastAPI REST: ``GET /health`` · ``POST /synthesize``(JSON) ·
    ``POST /transcribe``(multipart)
  - Gradio REST API: ``POST /gradio_api/call/{synthesize|transcribe|health}`` → ``event_id`` →
    ``GET /gradio_api/call/{api_name}/{event_id}``(SSE ``event: complete`` + JSON 문자열 1개)
  - Gradio 화면 ``/``: 상태 확인 · 문장 합성(TTS) · 말→글(STT) · (ZeroGPU면) 무동작 핑

``gradio``는 이 모듈을 import할 때가 아니라 UI를 붙일 때만 import한다 — 그래서 CI·백엔드 테스트는
gradio 없이 REST 부분(``create_gradio_api_app``)을 그대로 검증할 수 있다.
"""

from __future__ import annotations

import base64
import gc
import inspect
import io
import json
import os
import pathlib
import re
import secrets
import threading
import time
import wave
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import SERVICE_NAME, VERSION
from .config import VoiceServerConfig
from .engines import (
    EdgeTTSEngine,
    FasterWhisperEngine,
    MeloTTSKrEngine,
    OpenVoiceEngine,
    SileroVadGate,
    SttService,
)
from .errors import FALLBACK_STT, FALLBACK_TTS, VoiceServerError
from .limits import ThreadGate, peak_rss_mb, rss_mb, run_blocking_with_timeout
from .logging_utils import (
    Timer,
    configure_logging,
    current_request_id,
    log_event,
    reset_request_id,
    set_request_id,
)
from .pipeline import Synthesizer, resolve_profile, split_sentences
from .profiles import EMOTIONS, PROFILE_KEYS
from .schemas import SynthesizeRequest
from .voices import ConsentError, ReferenceAudioError, ReferenceVoiceStore

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
TRANSPORT_FREE = "hf-gradio-free"
GRADIO_UI_PATH = "/"

FREE_IDLE_SLEEP_HOURS = 48
KEEP_ALIVE_HINT = (
    "HF 무료 하드웨어는 약 48시간 무사용이면 잠들어요. 잠든 Space에 첫 요청이 오면 HF가 자동으로 "
    "다시 깨우고(콜드스타트), 첫 응답은 모델 로딩 때문에 수십 초~수 분 걸릴 수 있어요. "
    "별도의 가짜 keep-alive 요청은 보내지 않아요 — 누군가 실제로 쓰면 깨어 있는 시간이 이어져요."
)
WARMING_RETRY_AFTER_S = 5

# 무료 CPU 경로에서 강제하는 스레드 수(2 vCPU · 동시 요청 1)
FREE_TORCH_THREADS = 2
FREE_THREAD_ENV: dict[str, str] = {
    "OMP_NUM_THREADS": "2",
    "MKL_NUM_THREADS": "2",
    "OPENBLAS_NUM_THREADS": "2",
    "NUMEXPR_NUM_THREADS": "2",
    "TOKENIZERS_PARALLELISM": "false",
    "GRADIO_ANALYTICS_ENABLED": "False",
}


class GradioUnavailable(RuntimeError):
    """gradio 패키지가 없어 UI를 붙일 수 없다."""


# ── 메모리 가드 ──────────────────────────────────────────────────────────────


class MemoryGuard:
    """무료 CPU(2 vCPU)에서 메모리·스레드를 묶어 두는 최소 장치.

    - 스레드 수: 환경변수(OMP/MKL/…)와 ``torch.set_num_threads(2)``.
    - ``low_cpu_mem_usage=True``: ``from_pretrained`` 처럼 이 인자를 받는 로더에만 넘긴다.
      MeloTTS·faster-whisper(CTranslate2)·OpenVoice V2 로더는 이 인자를 받지 않으므로
      억지로 넘기지 않고, 로드 직후 ``gc.collect()``와 RSS 기록으로 관리한다(정직 표기).
    - ``collect()``: ``gc.collect()`` 호출 횟수·RSS를 남긴다.
    """

    def __init__(
        self,
        *,
        torch_threads: int = FREE_TORCH_THREADS,
        low_cpu_mem_usage: bool = True,
        env: dict[str, str] | None = None,
        torch_loader: Any = None,
    ) -> None:
        self.torch_threads = int(torch_threads)
        self.low_cpu_mem_usage = bool(low_cpu_mem_usage)
        self._env = dict(FREE_THREAD_ENV if env is None else env)
        self._torch_loader = torch_loader  # 테스트용: 가짜 torch 모듈
        self.applied: dict[str, Any] = {}
        self.gc_collections = 0
        self.low_cpu_mem_usage_passed = 0

    def apply(self) -> dict[str, Any]:
        """환경변수 기본값(이미 있으면 유지)·torch 스레드 수를 적용하고 결과를 돌려준다."""
        for key, value in self._env.items():
            os.environ.setdefault(key, value)
        torch_threads: int | None = None
        torch = None
        if self._torch_loader is not None:
            try:
                torch = self._torch_loader()
            except Exception:  # noqa: BLE001 — 가짜 torch 오류는 무시
                torch = None
        else:
            try:
                import torch as _torch  # type: ignore[import-not-found]

                torch = _torch
            except Exception:  # noqa: BLE001 — torch 미설치(가벼운 테스트)면 건너뛴다
                torch = None
        if torch is not None:
            try:
                torch.set_num_threads(self.torch_threads)
                torch_threads = self.torch_threads
            except Exception:  # noqa: BLE001 — 스레드 설정을 못 하면 정직하게 None
                torch_threads = None
        self.applied = {
            "torch_threads": torch_threads,
            "env": {k: os.environ.get(k) for k in self._env},
            "low_cpu_mem_usage": self.low_cpu_mem_usage,
            "low_cpu_mem_usage_passed": self.low_cpu_mem_usage_passed,
            "gc_collections": self.gc_collections,
        }
        return dict(self.applied)

    def collect(self) -> float:
        """``gc.collect()`` 후 현재 RSS(MB)를 돌려준다."""
        gc.collect()
        self.gc_collections += 1
        return rss_mb()

    def load_kwargs_for(self, loader: Any) -> dict[str, Any]:
        """로더가 ``low_cpu_mem_usage``를 받으면 ``{"low_cpu_mem_usage": True}``, 아니면 ``{}``."""
        if not self.low_cpu_mem_usage or loader is None:
            return {}
        try:
            params = inspect.signature(loader).parameters
        except (TypeError, ValueError):
            return {}
        if "low_cpu_mem_usage" in params:
            return {"low_cpu_mem_usage": True}
        return {}

    def note_low_cpu_mem_usage(self, passed: bool) -> None:
        if passed:
            self.low_cpu_mem_usage_passed += 1

    def snapshot(self) -> dict[str, Any]:
        out = {
            "torch_threads": self.applied.get("torch_threads"),
            "env": dict(self.applied.get("env") or {}),
            "low_cpu_mem_usage": self.low_cpu_mem_usage,
            "low_cpu_mem_usage_passed": self.low_cpu_mem_usage_passed,
            "gc_collections": self.gc_collections,
        }
        return out


# ── 지연 로딩 ────────────────────────────────────────────────────────────────


class LazyLoader:
    """모델을 첫 요청 때 한 번만 불러온다. 불러온 시간·실패를 이름별로 남긴다."""

    NAMES = ("stt", "tts", "openvoice")

    def __init__(
        self,
        *,
        stt: Any,
        tts: Any,
        openvoice: Any,
        guard: MemoryGuard | None = None,
    ) -> None:
        self._engines: dict[str, Any] = {"stt": stt, "tts": tts, "openvoice": openvoice}
        self._guard = guard or MemoryGuard()
        self._lock = threading.Lock()
        self.state: dict[str, dict[str, Any]] = {
            name: {
                "loaded": False,
                "loading": False,
                "error": None,
                "load_ms": None,
                "rss_mb": None,
            }
            for name in self.NAMES
        }
        self.load_events: list[str] = []

    def engine(self, name: str) -> Any:
        return self._engines[name]

    def _is_loaded(self, name: str) -> bool:
        engine = self._engines[name]
        return bool(self.state[name]["loaded"] or getattr(engine, "loaded", False))

    def ensure(self, name: str) -> Any:
        """엔진을 반환한다. 아직 안 불렸으면 여기서 한 번만 ``load()`` 한다."""
        if name not in self._engines:
            raise KeyError(name)
        if self._is_loaded(name):
            self.state[name]["loaded"] = True
            return self._engines[name]
        engine = self._engines[name]
        with self._lock:
            if self._is_loaded(name):
                self.state[name]["loaded"] = True
                return engine
            st = self.state[name]
            st["loading"] = True
            st["error"] = None
            started = time.perf_counter()
            try:
                load_fn = getattr(engine, "load", None)
                kwargs = self._guard.load_kwargs_for(load_fn) if callable(load_fn) else {}
                if callable(load_fn):
                    load_fn(**kwargs) if kwargs else load_fn()
                self._guard.note_low_cpu_mem_usage(bool(kwargs))
                st["loaded"] = True
                st["load_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
                self.load_events.append(name)
                st["rss_mb"] = self._guard.collect()
            except Exception as e:  # noqa: BLE001 — 실패를 상태에 남기고 그대로 올린다
                st["error"] = {
                    "code": getattr(e, "code", type(e).__name__),
                    "detail": str(getattr(e, "detail", e))[:300],
                    "load_ms": round((time.perf_counter() - started) * 1000.0, 1),
                }
                raise
            finally:
                st["loading"] = False
        return engine

    def snapshot(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for name in self.NAMES:
            st = self.state[name]
            out[name] = {
                "loaded": self._is_loaded(name),
                "loading": bool(st["loading"]),
                "error": st["error"],
                "load_ms": st["load_ms"],
                "rss_mb": st["rss_mb"],
            }
        return out

    def record_error(self, name: str, err: Any) -> None:
        """요청 처리 중 난 엔진 오류를 상태에 남긴다(health가 degraded로 보여 준다)."""
        self.state[name]["error"] = {
            "code": getattr(err, "code", type(err).__name__),
            "detail": str(getattr(err, "detail", err))[:300],
            "load_ms": None,
            "phase": "request",
        }

    def clear_error(self, name: str) -> None:
        """다음 요청이 성공하면 이전 요청 오류 표시를 지운다."""
        if self.state[name]["loaded"]:
            self.state[name]["error"] = None


# ── 도우미 ───────────────────────────────────────────────────────────────────


def _env_bool(name: str, default: bool = False) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def _json_str(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def _headers_dict(headers: Any) -> dict[str, str]:
    if headers is None:
        return {}
    try:
        return {str(k).lower(): str(v) for k, v in dict(headers).items()}
    except (TypeError, ValueError):
        return {}


def _engine_status(engine: Any) -> dict[str, Any]:
    status = getattr(engine, "status", None)
    if callable(status):
        try:
            return dict(status())
        except Exception as e:  # noqa: BLE001
            return {
                "name": getattr(engine, "name", type(engine).__name__),
                "status_error": type(e).__name__,
            }
    return {"name": getattr(engine, "name", type(engine).__name__)}


def _wav_duration_s(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate = w.getframerate()
            return round(w.getnframes() / float(rate), 2) if rate > 0 else 0.0
    except (wave.Error, EOFError):
        return 0.0


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# ── 서비스 (REST · Gradio API · 화면이 함께 쓰는 창구) ───────────────────────


class GradioVoiceService:
    """무료 Gradio Space에서 STT·TTS를 처리하는 동기 서비스.

    FastAPI sync 라우트와 Gradio 핸들러(스레드)가 함께 부른다. 동시 요청 수는
    ``limits.ThreadGate``(기본 1)로 제한하고, 대기열 초과 429 · 대기 시간 초과 503 ·
    처리 시간 초과 504를 기존 ``errors`` 규약 그대로 돌려준다.
    """

    def __init__(
        self,
        config: VoiceServerConfig | None = None,
        *,
        stt: Any = None,
        tts: Any = None,
        openvoice: Any = None,
        voices: ReferenceVoiceStore | None = None,
        gate: ThreadGate | None = None,
        guard: MemoryGuard | None = None,
        edge_tts: EdgeTTSEngine | None = None,
        edge_tts_fallback: bool | None = None,
        clock: Any = None,
    ) -> None:
        cfg = config or VoiceServerConfig.from_env()
        self.config = cfg
        self.guard = guard or MemoryGuard()
        self.voices = voices or ReferenceVoiceStore(cfg.resolved_reference_dir())
        # 0원 무료 경로: GPU·유료 장치를 쓰지 않는다(ZeroGPU 에뮬레이션이 켜져 있어도 CPU만).
        self.device = "cpu"
        self.tts_engine = (
            tts
            if tts is not None
            else MeloTTSKrEngine(device="cpu", cache_dir=cfg.resolved_melo_cache_dir())
        )
        self.openvoice = (
            openvoice
            if openvoice is not None
            else OpenVoiceEngine(checkpoints_dir=cfg.resolved_openvoice_checkpoints(), device="cpu")
        )
        self.stt = (
            stt
            if stt is not None
            else SttService(
                FasterWhisperEngine(
                    model=cfg.stt_model,
                    device="cpu",
                    compute_type=(cfg.stt_compute_type or "int8"),
                    download_root=cfg.resolved_cache_dir() / "whisper",
                    language=cfg.stt_language,
                    beam_size=cfg.stt_beam_size,
                ),
                SileroVadGate(
                    enabled=cfg.vad_enabled,
                    threshold=cfg.vad_threshold,
                    min_speech_ms=cfg.vad_min_speech_ms,
                ),
            )
        )
        self.loader = LazyLoader(
            stt=self.stt, tts=self.tts_engine, openvoice=self.openvoice, guard=self.guard
        )
        self.synth = Synthesizer(
            self.tts_engine,
            self.openvoice,
            self.voices,
            openvoice_enabled=cfg.openvoice_enabled,
            openvoice_timeout_s=cfg.openvoice_timeout_s,
        )
        self.gate = gate or ThreadGate(cfg.max_concurrency, cfg.max_queue)
        if edge_tts_fallback is None:
            self.edge_tts_fallback = bool(edge_tts is not None) or _env_bool(
                "EDGE_TTS_FALLBACK", False
            )
        else:
            self.edge_tts_fallback = bool(edge_tts_fallback)
        self._edge: EdgeTTSEngine | None = edge_tts if self.edge_tts_fallback else None
        if self._edge is None and self.edge_tts_fallback:
            self._edge = EdgeTTSEngine(
                voice=(os.environ.get("EDGE_TTS_VOICE") or "").strip() or None
            )
        self._clock = clock or time.time
        self.started_at = float(self._clock())
        self.requests_count: dict[str, int] = {"synthesize": 0, "transcribe": 0, "health": 0}
        self._out_dir = cfg.resolved_cache_dir() / "gradio_out"

    # ── 인증(선택) ──────────────────────────────────────────────────────────

    def check_token(self, headers: Any) -> None:
        """``VOICE_SERVER_TOKEN``이 있으면 ``Authorization: Bearer <토큰>``을 요구한다."""
        token = (self.config.token or "").strip()
        if not token:
            return
        hdrs = _headers_dict(headers)
        auth = hdrs.get("authorization", "")
        supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not supplied or not secrets.compare_digest(supplied.encode(), token.encode()):
            raise VoiceServerError(
                "unauthorized",
                "음성 서버 토큰이 필요해요",
                status_code=401,
                extra={"www_authenticate": "Bearer"},
            )

    # ── health ──────────────────────────────────────────────────────────────

    def health(self) -> dict[str, Any]:
        self.requests_count["health"] += 1
        cfg = self.config
        models = self.loader.snapshot()
        loading = [name for name, st in models.items() if st["loading"]]
        errors = {name: st["error"] for name, st in models.items() if st["error"]}
        any_loaded = any(st["loaded"] for st in models.values())
        if loading:
            status = "warming_up"
        elif errors:
            status = "degraded"
        elif any_loaded:
            status = "ready"
        else:
            status = "cold_start"
        engines = {
            "stt": _engine_status(getattr(self.stt, "whisper", self.stt)),
            "vad": _engine_status(getattr(self.stt, "vad", SileroVadGate(enabled=cfg.vad_enabled))),
            "tts": _engine_status(self.tts_engine),
            "openvoice": _engine_status(self.openvoice),
        }
        if self._edge is not None:
            engines["edge_tts"] = _engine_status(self._edge)
        return {
            "status": status,
            "service": SERVICE_NAME,
            "version": VERSION,
            "transport": TRANSPORT_FREE,
            "free": {
                "paid_apis": [],
                "paid_gpu": False,
                "hf_pro_required": False,
                "user_api_keys_required": 0,
                "cost_krw": 0,
            },
            "cold_start": {
                "first_request": not any_loaded,
                "models_loaded": any_loaded,
                "loading": loading,
                "warm": any_loaded,
                "retry_after_s": WARMING_RETRY_AFTER_S if loading else None,
                "models": models,
            },
            "idle_sleep": {
                "free_hardware_sleep_hours": FREE_IDLE_SLEEP_HOURS,
                "auto_wake_on_visit": True,
                "keep_alive_hint": KEEP_ALIVE_HINT,
            },
            "engines": engines,
            "edge_tts_fallback": {
                "enabled": bool(self.edge_tts_fallback),
                "installed": EdgeTTSEngine.installed(),
                "unofficial": True,
                "note": "선택 0원 폴백(기본 꺼짐) — MeloTTS를 못 쓸 때만 edge-tts로 읽어요",
            },
            "memory": {"rss_mb": rss_mb(), "peak_rss_mb": peak_rss_mb()},
            "memory_guard": self.guard.snapshot(),
            "limits": self.gate.snapshot(),
            "requests": dict(self.requests_count),
            "uptime_s": round(max(0.0, float(self._clock()) - self.started_at), 1),
            "cache": cfg.cache_summary(),
            "auth_enabled": bool((cfg.token or "").strip()),
            "device": self.device,
            "openvoice_enabled": cfg.resolved_openvoice_mode(),
            "profile_default": cfg.profile_default,
            "started_at": _now_iso(),
            "request_id": current_request_id(),
        }

    # ── 입력 검증 ────────────────────────────────────────────────────────────

    def _check_text(self, text: str) -> str:
        clean = (text or "").strip()
        if not clean:
            raise VoiceServerError(
                "empty_text",
                "읽을 문장이 비어 있어요",
                status_code=422,
                fallback_chain=list(FALLBACK_TTS),
            )
        if len(clean) > self.config.max_text_chars:
            raise VoiceServerError(
                "text_too_long",
                f"한 번에 {self.config.max_text_chars}자까지 합성할 수 있어요",
                status_code=422,
                fallback_chain=list(FALLBACK_TTS),
                extra={"max_chars": self.config.max_text_chars},
            )
        return clean

    def _resolve_or_422(self, body: SynthesizeRequest):
        try:
            return resolve_profile(
                profile=body.profile,
                emotion=body.emotion,
                style=body.style,
                default=self.config.profile_default,
                speed=body.speed,
                tau=body.tau,
            )
        except ValueError as e:
            code = str(e) or "unknown_profile"
            raise VoiceServerError(
                code,
                "고를 수 있는 감정/속도 프리셋이 아니에요",
                status_code=422,
                fallback_chain=list(FALLBACK_TTS),
                extra={"allowed": list(PROFILE_KEYS), "emotions": list(EMOTIONS)},
            ) from e

    # ── 합성 ────────────────────────────────────────────────────────────────

    def synthesize(self, body: SynthesizeRequest, *, headers: Any = None) -> dict[str, Any]:
        self.check_token(headers)
        self.requests_count["synthesize"] += 1
        cfg = self.config
        text = self._check_text(body.text)
        resolved = self._resolve_or_422(body)
        with self.gate.slot(cfg.queue_timeout_s, stage="tts"):
            outcome = run_blocking_with_timeout(
                self._synthesize_blocking,
                cfg.request_timeout_s,
                text,
                resolved=resolved,
                reference_voice_id=body.reference_voice_id,
                openvoice_mode=body.openvoice,
                stage="tts",
            )
        audio: bytes = outcome.pop("audio")
        warn = outcome.get("warning")
        log_event(
            "gradio.synthesize.done",
            chars=len(text),
            engine=outcome.get("engine"),
            voice_profile=(outcome.get("voice_profile") or {}).get("key"),
            openvoice_applied=(outcome.get("openvoice") or {}).get("applied"),
            warning=warn,
            total_ms=outcome.get("total_ms"),
            rss_mb=outcome.get("rss_mb"),
        )
        return {
            "audio_base64": base64.b64encode(audio).decode("ascii"),
            **{k: v for k, v in outcome.items() if k != "provider"},
            "provider": "voice_server_gradio",
            "transport": TRANSPORT_FREE,
            "cost": {"krw": 0, "paid_api_used": False},
            "request_id": current_request_id(),
        }

    def _synthesize_blocking(
        self,
        text: str,
        *,
        resolved: Any,
        reference_voice_id: str | None,
        openvoice_mode: str | None,
    ) -> dict[str, Any]:
        try:
            self.loader.ensure("tts")
            outcome = self.synth.synthesize(
                text,
                resolved=resolved,
                reference_voice_id=reference_voice_id,
                openvoice_mode=openvoice_mode,
            )
            self.loader.clear_error("tts")
            return outcome
        except VoiceServerError as err:
            if self._edge is None or getattr(err, "stage", "tts") != "tts":
                raise
            self.loader.record_error("tts", err)
            return self._synthesize_with_edge(text, resolved=resolved, reason=str(err.code))

    def _synthesize_with_edge(self, text: str, *, resolved: Any, reason: str) -> dict[str, Any]:
        """MeloTTS 실패 때만 부르는 선택 0원 폴백(비공식 edge-tts). 유료 API가 아니다."""
        started = time.perf_counter()
        edge: EdgeTTSEngine = self._edge  # type: ignore[assignment]
        res = edge.synthesize(
            text, speed=resolved.speed, pitch=resolved.pitch, profile=resolved.key
        )
        audio = res["audio"]
        size = max(1, len(audio))
        return {
            "audio": audio,
            "content_type": res.get("content_type", "audio/mpeg"),
            "engine": "edge-tts",
            "engine_chain": ["edge-tts"],
            "steps": [
                {"step": "melotts", "ok": False, "reason": reason},
                {
                    "step": "edge-tts",
                    "ok": True,
                    "engine": "edge-tts",
                    "voice": res.get("voice"),
                    "unofficial": True,
                },
            ],
            "fallback_chain": ["edge_tts", "browser_tts", "text"],
            "voice_profile": resolved.as_dict(),
            "openvoice": {
                "mode": "false",
                "requested": False,
                "applied": False,
                "reason": "skipped_edge_tts_fallback",
                "tau": round(resolved.tau, 3),
                "reference_voice_id": None,
            },
            "warning": f"melotts_fallback:edge_tts ({reason})",
            # edge-tts는 48kbps MP3라 길이는 비트레이트로 추정한다(정확한 값 아님).
            "duration_s": round(size / 6000.0, 2),
            "duration_estimated": True,
            "sample_rate": int(res.get("sample_rate") or 24000),
            "total_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "rss_mb": res.get("rss_mb"),
            "edge_tts": {
                "unofficial": True,
                "voice": res.get("voice"),
                "rate": res.get("rate"),
                "pitch": res.get("pitch"),
                "cost_krw": 0,
            },
        }

    def synthesize_stream_events(
        self, body: SynthesizeRequest, *, headers: Any = None
    ) -> list[dict[str, Any]]:
        """문장별 합성 이벤트 목록(``/synthesize/stream``과 같은 모양) — REST 스트림용."""
        self.check_token(headers)
        text = self._check_text(body.text)
        resolved = self._resolve_or_422(body)
        chunks = split_sentences(
            text,
            max_chars=self.config.stream_chunk_chars,
            max_chunks=self.config.stream_max_chunks,
        )
        events: list[dict[str, Any]] = []
        for idx, chunk in enumerate(chunks):
            try:
                payload = self.synthesize(
                    SynthesizeRequest(
                        text=chunk,
                        profile=body.profile,
                        emotion=body.emotion,
                        style=body.style,
                        speed=body.speed,
                        tau=body.tau,
                        voice=body.voice,
                        reference_voice_id=body.reference_voice_id,
                        openvoice=body.openvoice,
                    )
                )
            except VoiceServerError as err:
                events.append(
                    {
                        "type": "error",
                        "index": idx,
                        "error": err.code,
                        "detail": err.detail,
                        "fallback_chain": err.fallback_chain or list(FALLBACK_TTS),
                    }
                )
                break
            events.append(
                {
                    "type": "audio_chunk",
                    "index": idx,
                    "text": chunk,
                    "audio_base64": payload.pop("audio_base64"),
                    "content_type": payload.get("content_type"),
                    "provider": payload.get("provider"),
                    "engine": payload.get("engine"),
                    "duration_s": payload.get("duration_s"),
                    "sample_rate": payload.get("sample_rate"),
                    "openvoice": payload.get("openvoice"),
                    "warning": payload.get("warning"),
                    "voice_profile": payload.get("voice_profile"),
                }
            )
        return {"voice_profile": resolved.as_dict(), "chunks": len(chunks), "events": events}

    # ── 전사 ────────────────────────────────────────────────────────────────

    def transcribe(
        self, data: bytes, *, language: str = "ko", headers: Any = None
    ) -> dict[str, Any]:
        self.check_token(headers)
        self.requests_count["transcribe"] += 1
        cfg = self.config
        if not data:
            raise VoiceServerError(
                "empty_audio",
                "오디오 파일이 비어 있어요",
                status_code=422,
                fallback_chain=list(FALLBACK_STT),
            )
        if len(data) > cfg.max_audio_bytes:
            raise VoiceServerError(
                "audio_too_large",
                f"오디오는 {cfg.max_audio_bytes}바이트 이하여야 해요",
                status_code=413,
                fallback_chain=list(FALLBACK_STT),
            )
        started = time.perf_counter()
        with self.gate.slot(cfg.queue_timeout_s, stage="stt"):
            vad_result = self.stt.vad_gate(data)
            if vad_result.get("checked") and vad_result.get("speech") is False:
                elapsed = round((time.perf_counter() - started) * 1000.0, 1)
                log_event(
                    "gradio.transcribe.skipped_silence",
                    backend=vad_result.get("backend"),
                    vad_ms=elapsed,
                    size_bytes=len(data),
                )
                return {
                    "transcript": "",
                    "duration_s": _wav_duration_s(data),
                    "provider": "voice_server_gradio",
                    "transport": TRANSPORT_FREE,
                    "language": None,
                    "skipped_stt": True,
                    "vad": vad_result,
                    "model": getattr(getattr(self.stt, "whisper", None), "model_name", None),
                    "transcribe_ms": None,
                    "warning": None,
                    "cost": {"krw": 0, "paid_api_used": False},
                    "request_id": current_request_id(),
                    "total_ms": elapsed,
                }
            result = run_blocking_with_timeout(
                self._transcribe_blocking,
                cfg.request_timeout_s,
                data,
                language=(language or cfg.stt_language)[:8],
                stage="stt",
            )
        elapsed = round((time.perf_counter() - started) * 1000.0, 1)
        log_event(
            "gradio.transcribe.done",
            chars=len(result.get("transcript") or ""),
            skipped_stt=False,
            vad_backend=(vad_result or {}).get("backend"),
            total_ms=elapsed,
            model=result.get("model"),
        )
        return {
            "transcript": result.get("transcript") or "",
            "duration_s": float(result.get("duration_s") or 0.0),
            "provider": "voice_server_gradio",
            "transport": TRANSPORT_FREE,
            "language": result.get("language"),
            "skipped_stt": False,
            "vad": vad_result,
            "model": result.get("model"),
            "transcribe_ms": result.get("transcribe_ms"),
            "warning": result.get("warning"),
            "cost": {"krw": 0, "paid_api_used": False},
            "request_id": current_request_id(),
            "total_ms": elapsed,
        }

    def _transcribe_blocking(self, data: bytes, *, language: str | None = None) -> dict[str, Any]:
        self.loader.ensure("stt")
        return self.stt.transcribe(data, language=language)

    # ── 화면용 임시 파일 ─────────────────────────────────────────────────────

    def write_temp_audio(self, audio: bytes, *, content_type: str = "audio/wav") -> pathlib.Path:
        """합성 결과를 화면 재생용 파일로 잠깐 쓴다. 최근 20개만 남기고 오래된 것은 지운다."""
        self._out_dir.mkdir(parents=True, exist_ok=True)
        ext = ".mp3" if "mpeg" in (content_type or "") else ".wav"
        path = self._out_dir / f"tts-{secrets.token_hex(6)}{ext}"
        path.write_bytes(audio)
        files = sorted(self._out_dir.glob("tts-*"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[20:]:
            try:
                old.unlink()
            except OSError:
                pass
        return path


# ── FastAPI 앱 (REST: /health · /synthesize · /transcribe) ────────────────────


def _valid_request_id(value: str) -> bool:
    return bool(value and REQUEST_ID_RE.match(value))


def _error_response(err: VoiceServerError) -> JSONResponse:
    headers: dict[str, str] = {}
    if err.retry_after_s is not None:
        headers["Retry-After"] = str(int(err.retry_after_s))
    if err.code == "unauthorized":
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        err.as_body(current_request_id()), status_code=err.status_code, headers=headers
    )


def _validation_body(exc: RequestValidationError) -> dict[str, Any]:
    items = [
        {
            "loc": [str(p) for p in err.get("loc", [])],
            "msg": str(err.get("msg", "")),
            "type": str(err.get("type", "")),
        }
        for err in exc.errors()
    ]
    return {"error": "validation_error", "detail": items, "request_id": current_request_id()}


def create_gradio_api_app(service: GradioVoiceService) -> FastAPI:
    """REST 부분만 담은 FastAPI 앱(gradio 없이 만들 수 있다 — CI·단위 테스트용)."""
    cfg = service.config
    configure_logging(cfg.log_level)
    cfg.apply_cache_env()  # HF_HOME·MELO_CACHE_DIR·OPENVOICE_CACHE_DIR 캐시 재사용
    service.guard.apply()

    app = FastAPI(title="떼돈 voice_server — 0원 무료 Gradio Space", version=VERSION)
    app.state.voice_service = service
    app.state.config = cfg

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = (request.headers.get("x-request-id") or "").strip()
        request_id = incoming if _valid_request_id(incoming) else f"vg-{secrets.token_hex(8)}"
        token = set_request_id(request_id)
        timer = Timer()
        status = 500
        try:
            with timer:
                response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-Id"] = request_id
            return response
        finally:
            log_event(
                "request",
                method=request.method,
                path=request.url.path,
                status=status,
                duration_ms=timer.ms,
                request_id=request_id,
            )
            reset_request_id(token)

    @app.exception_handler(VoiceServerError)
    async def _voice_server_error(request: Request, exc: VoiceServerError):
        log_event(
            "error",
            level=30 if exc.status_code < 500 else 40,
            code=exc.code,
            status=exc.status_code,
            path=request.url.path,
            detail=exc.detail[:200],
        )
        return _error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(_validation_body(exc), status_code=422)

    @app.exception_handler(Exception)
    async def _unexpected_error(request: Request, exc: Exception):
        log_event("unhandled_error", level=40, path=request.url.path, error=type(exc).__name__)
        return JSONResponse(
            {
                "error": "internal_error",
                "detail": "음성 서버 내부 오류가 났어요",
                "fallback_chain": list(FALLBACK_TTS),
                "request_id": current_request_id(),
            },
            status_code=500,
        )

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse(service.health(), status_code=200)

    @app.get("/api/index")
    def index() -> dict[str, Any]:
        return {
            "service": SERVICE_NAME,
            "version": VERSION,
            "transport": TRANSPORT_FREE,
            "free": {"cost_krw": 0, "paid_apis": [], "hf_pro_required": False},
            "endpoints": [
                "GET /health",
                "POST /synthesize",
                "POST /transcribe",
                "POST /voices/reference",
                "GET /voices",
                "POST /gradio_api/call/synthesize",
                "POST /gradio_api/call/transcribe",
                "POST /gradio_api/call/health",
            ],
        }

    @app.post("/synthesize")
    def synthesize_route(body: SynthesizeRequest, request: Request) -> JSONResponse:
        payload = service.synthesize(body, headers=dict(request.headers))
        return JSONResponse(payload, status_code=200)

    @app.post("/transcribe")
    def transcribe_route(
        request: Request,
        file: Annotated[UploadFile, File()],
        language: Annotated[str, Form()] = "ko",
    ) -> JSONResponse:
        data = file.file.read(cfg.max_audio_bytes + 1)
        payload = service.transcribe(data, language=language, headers=dict(request.headers))
        return JSONResponse(payload, status_code=200)

    @app.post("/voices/reference", status_code=201)
    def register_reference_route(
        request: Request,
        voice_id: Annotated[str, Form()],
        file: Annotated[UploadFile, File()],
        consent_confirmed: Annotated[bool, Form()] = False,
        owner: Annotated[str, Form()] = "",
        license: Annotated[str, Form()] = "",  # noqa: A002 — 외부 계약 필드 이름
        purpose: Annotated[str, Form()] = "",
    ) -> JSONResponse:
        """기준 음성 등록 — 기존 ``voices.ReferenceVoiceStore`` 규칙 그대로(동의·권한 4개 필수).

        무료 Space의 50GB 디스크는 재시작 때 비워지므로 등록한 기준 음성도 사라진다(정직 한계).
        """
        service.check_token(request.headers)
        data = file.file.read(cfg.reference_max_bytes + 1)
        try:
            ref = service.voices.register(
                voice_id,
                data,
                consent_confirmed=consent_confirmed,
                owner=owner,
                license=license,
                purpose=purpose,
                max_bytes=cfg.reference_max_bytes,
            )
        except ConsentError as e:
            raise VoiceServerError(
                e.code, e.detail, status_code=422, extra={"missing": e.missing}
            ) from e
        except ReferenceAudioError as e:
            raise VoiceServerError(e.code, e.detail, status_code=e.status_code) from e
        log_event(
            "gradio.voices.reference.registered",
            voice_id=ref.voice_id,
            license=ref.license,
            size_bytes=ref.size_bytes,
            duration_s=ref.duration_s,
        )
        return JSONResponse(
            {
                "voice_id": ref.voice_id,
                "stored": True,
                "consent_confirmed": True,
                "owner": ref.owner,
                "license": ref.license,
                "purpose": ref.purpose,
                "audio_sha256": ref.sha256,
                "size_bytes": ref.size_bytes,
                "sample_rate": ref.sample_rate,
                "duration_s": ref.duration_s,
                "created_at": ref.created_at,
                "provider": "voice_server_gradio",
                "cost": {"krw": 0, "paid_api_used": False},
                "relative_paths_wiped_on_restart": True,
                "request_id": current_request_id(),
            },
            status_code=201,
        )

    @app.get("/voices")
    def list_reference_voices(request: Request) -> dict[str, Any]:
        service.check_token(request.headers)
        voices = service.voices.list()
        return {"voices": voices, "count": len(voices), "request_id": current_request_id()}

    return app


# ── Gradio 화면 + Gradio REST API (/gradio_api/call/...) ─────────────────────


def build_gradio_ui(service: GradioVoiceService, *, gpu_probe: Any = None) -> Any:
    """``gr.Blocks`` 화면과 ``gr.api``(synthesize · transcribe · health)를 만든다."""
    import gradio as gr

    from .engines.edge_tts import PROFILE_VOICES

    def _api_headers(request: Any) -> dict[str, str]:
        return _headers_dict(getattr(request, "headers", None)) if request is not None else {}

    def api_health(request=None):
        """0원 무료 음성 서버 상태(콜드스타트·메모리·한도)를 JSON 문자열로 돌려준다."""
        token = set_request_id(f"vg-{secrets.token_hex(8)}")
        try:
            return _json_str(service.health())
        finally:
            reset_request_id(token)

    def api_synthesize(text, profile="", openvoice="", voice="", request=None):
        """한국어 문장을 0원 TTS(MeloTTS KR → 선택 OpenVoice V2)로 합성해 JSON 문자열로 돌려준다.

        반환 JSON: audio_base64 · content_type · duration_s · engine · warning · fallback_chain …
        """
        token = set_request_id(f"vg-{secrets.token_hex(8)}")
        try:
            try:
                body = SynthesizeRequest(
                    text=text or "",
                    profile=(profile or "").strip() or None,
                    openvoice=(openvoice or "").strip().lower() or None,
                    voice=(voice or "").strip() or None,
                )
            except Exception as e:  # noqa: BLE001 — pydantic ValidationError
                return _json_str(
                    {
                        "error": "validation_error",
                        "detail": str(e)[:300],
                        "request_id": current_request_id(),
                    }
                )
            try:
                return _json_str(service.synthesize(body, headers=_api_headers(request)))
            except VoiceServerError as e:
                return _json_str(e.as_body(current_request_id()))
        finally:
            log_event("gradio.api.synthesize", ok=True)
            reset_request_id(token)

    def api_transcribe(audio_base64, language="ko", request=None):
        """base64 오디오(WAV 등)를 0원 STT(Silero VAD + faster-whisper)로 전사해
        JSON 문자열로 돌려준다."""
        token = set_request_id(f"vg-{secrets.token_hex(8)}")
        try:
            try:
                data = base64.b64decode((audio_base64 or "").encode("ascii"), validate=False)
            except Exception:  # noqa: BLE001
                data = b""
            if not data:
                return _json_str(
                    {
                        "error": "invalid_audio",
                        "detail": "base64 오디오를 읽지 못했어요",
                        "fallback_chain": list(FALLBACK_STT),
                        "request_id": current_request_id(),
                    }
                )
            try:
                return _json_str(
                    service.transcribe(
                        data, language=(language or "ko"), headers=_api_headers(request)
                    )
                )
            except VoiceServerError as e:
                return _json_str(e.as_body(current_request_id()))
        finally:
            reset_request_id(token)

    # from __future__ import annotations 때문에 소스의 타입 힌트는 문자열로 남고, 이 모듈 전역에는
    # gradio(gr)가 없다(지연 import). gr.api는 실제 타입 객체가 필요하므로 여기서 직접 붙인다.
    api_health.__annotations__ = {"request": gr.Request, "return": str}
    api_synthesize.__annotations__ = {
        "text": str,
        "profile": str,
        "openvoice": str,
        "voice": str,
        "request": gr.Request,
        "return": str,
    }
    api_transcribe.__annotations__ = {
        "audio_base64": str,
        "language": str,
        "request": gr.Request,
        "return": str,
    }

    def ui_health() -> dict[str, Any]:
        return service.health()

    def ui_synthesize(text: str, profile: str, openvoice: str):
        token = set_request_id(f"vg-{secrets.token_hex(8)}")
        try:
            try:
                body = SynthesizeRequest(
                    text=text or "",
                    profile=(profile or "").strip() or None,
                    openvoice=(openvoice or "").strip().lower() or None,
                )
                payload = service.synthesize(body)
            except VoiceServerError as e:
                return None, e.as_body(current_request_id())
            except Exception as e:  # noqa: BLE001 — pydantic ValidationError 포함
                return None, {
                    "error": "synthesize_failed",
                    "detail": f"{type(e).__name__}: {str(e)[:200]}",
                    "request_id": current_request_id(),
                }
            audio = base64.b64decode(payload.pop("audio_base64"))
            path = service.write_temp_audio(
                audio, content_type=str(payload.get("content_type") or "audio/wav")
            )
            info = {
                key: payload.get(key)
                for key in (
                    "engine",
                    "content_type",
                    "duration_s",
                    "sample_rate",
                    "warning",
                    "total_ms",
                    "rss_mb",
                    "fallback_chain",
                    "openvoice",
                    "voice_profile",
                    "cost",
                )
            }
            return str(path), info
        finally:
            reset_request_id(token)

    def ui_transcribe(audio_path: str | None, language: str):
        token = set_request_id(f"vg-{secrets.token_hex(8)}")
        try:
            if not audio_path:
                return "", {"error": "empty_audio", "detail": "음성 파일을 먼저 넣어 주세요"}
            try:
                data = pathlib.Path(audio_path).read_bytes()[: service.config.max_audio_bytes + 1]
                payload = service.transcribe(data, language=(language or "ko"))
            except VoiceServerError as e:
                return "", e.as_body(current_request_id())
            except Exception as e:  # noqa: BLE001
                return "", {
                    "error": "transcribe_failed",
                    "detail": f"{type(e).__name__}: {str(e)[:200]}",
                }
            info = {
                key: payload.get(key)
                for key in (
                    "duration_s",
                    "language",
                    "skipped_stt",
                    "vad",
                    "model",
                    "transcribe_ms",
                    "warning",
                    "total_ms",
                    "cost",
                )
            }
            return str(payload.get("transcript") or ""), info
        finally:
            reset_request_id(token)

    edge_note = (
        f"edge-tts 폴백 켜짐(기본 음성 {PROFILE_VOICES['calm']}, 비공식)"
        if service.edge_tts_fallback
        else "MeloTTS KR만 사용(edge-tts 폴백 꺼짐)"
    )
    with gr.Blocks(title="떼돈 0원 무료 음성 (HF 무료 Space)") as demo:
        gr.api(api_health, api_name="health")
        gr.api(api_synthesize, api_name="synthesize")
        gr.api(api_transcribe, api_name="transcribe")
        gr.Markdown(
            "# 🎙️ 떼돈 v1.5 0원 무료 음성 — HF 무료 Space\n"
            "유료 API·유료 GPU·HF PRO 없이 CPU에서 돌아요. 모델은 첫 요청 때 불러오며(지연 로딩), "
            "무료 하드웨어는 약 48시간 무사용이면 잠들고 첫 요청에서 자동으로 깨어나요"
            "(콜드스타트).\n\n"
            f"- 동시 요청 **{service.config.max_concurrency}명**"
            f"(대기열 {service.config.max_queue}명)\n"
            f"- 상태: {edge_note}\n"
            f"- REST: `GET /health` · `POST /synthesize` · `POST /transcribe` · "
            "Gradio API: `/gradio_api/call/synthesize` · `/gradio_api/call/transcribe` · "
            "`/gradio_api/call/health`"
        )
        with gr.Row():
            status_btn = gr.Button("상태 새로고침")
            status_json = gr.JSON(label="상태 (/health)")
        status_btn.click(fn=ui_health, inputs=None, outputs=status_json)

        with gr.Tab("문장 읽기 (TTS · 0원)"):
            text_in = gr.Textbox(
                value="안녕하세요, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요.",
                label="읽을 문장 (한국어)",
                lines=3,
            )
            with gr.Row():
                profile_in = gr.Dropdown(
                    choices=list(PROFILE_KEYS),
                    value=service.config.profile_default,
                    label="감정/속도 프리셋",
                )
                ov_in = gr.Dropdown(
                    choices=["auto", "true", "false"], value="auto", label="OpenVoice 톤 변환"
                )
            tts_btn = gr.Button("0원으로 합성", variant="primary")
            audio_out = gr.Audio(label="합성 결과", type="filepath", autoplay=False)
            tts_info = gr.JSON(label="합성 정보")
            tts_btn.click(
                fn=ui_synthesize,
                inputs=[text_in, profile_in, ov_in],
                outputs=[audio_out, tts_info],
            )

        with gr.Tab("말 → 글 (STT · 0원)"):
            mic_in = gr.Audio(type="filepath", label="음성 파일 (WAV 권장)")
            lang_in = gr.Textbox(value="ko", label="언어")
            stt_btn = gr.Button("0원으로 전사", variant="primary")
            stt_out = gr.Textbox(label="전사 결과", lines=3)
            stt_info = gr.JSON(label="전사 정보")
            stt_btn.click(fn=ui_transcribe, inputs=[mic_in, lang_in], outputs=[stt_out, stt_info])

        if gpu_probe is not None:
            with gr.Tab("ZeroGPU 무동작 핑 (선택)"):
                gr.Markdown(
                    "무료 ZeroGPU 하드웨어(Gradio SDK 전용)는 `@spaces.GPU` 함수가 최소 1개 있어야 "
                    "시작해요. 이 버튼은 GPU를 쓰지 않는 음성 엔진이 CPU에서 도는지만 확인해요 — "
                    "누르지 않으면 GPU 할당을 요청하지 않아요(무료 일일 GPU 한도 소모 없음)."
                )
                ping_btn = gr.Button("ZeroGPU 무동작 핑")
                ping_out = gr.Textbox(label="결과")
                ping_btn.click(fn=gpu_probe, inputs=None, outputs=ping_out)
    return demo


def create_gradio_app(
    config: VoiceServerConfig | None = None,
    *,
    stt: Any = None,
    tts: Any = None,
    openvoice: Any = None,
    voices: ReferenceVoiceStore | None = None,
    gate: ThreadGate | None = None,
    guard: MemoryGuard | None = None,
    edge_tts: EdgeTTSEngine | None = None,
    edge_tts_fallback: bool | None = None,
    gpu_probe: Any = None,
    mount_ui: bool = True,
) -> FastAPI:
    """0원 무료 Gradio Space용 FastAPI+Gradio 앱을 만든다.

    ``mount_ui=False``면 gradio 없이 REST 부분만 만든다. ``mount_ui=True``는 gradio가
    설치돼 있어야 하고(없으면 ``GradioUnavailable``), ``gr.mount_gradio_app(app, demo, "/")``로
    화면과 ``/gradio_api/call/*`` REST를 같은 FastAPI 앱에 붙인다.
    """
    service = GradioVoiceService(
        config,
        stt=stt,
        tts=tts,
        openvoice=openvoice,
        voices=voices,
        gate=gate,
        guard=guard,
        edge_tts=edge_tts,
        edge_tts_fallback=edge_tts_fallback,
    )
    app = create_gradio_api_app(service)
    if mount_ui:
        try:
            import gradio as gr
        except Exception as e:  # noqa: BLE001 — gradio 미설치
            raise GradioUnavailable(
                "gradio가 설치되어 있지 않아 화면·Gradio API를 붙일 수 없어요. "
                "`pip install gradio`(HF Space는 기본 설치) 후 다시 시도하거나 "
                "mount_ui=False로 REST만 써요"
            ) from e
        demo = build_gradio_ui(service, gpu_probe=gpu_probe)
        mounted = gr.mount_gradio_app(app, demo, path=GRADIO_UI_PATH)
        app = mounted or app
        app.state.gradio_demo = demo
    return app


__all__ = [
    "FREE_IDLE_SLEEP_HOURS",
    "GRADIO_UI_PATH",
    "KEEP_ALIVE_HINT",
    "GradioUnavailable",
    "GradioVoiceService",
    "LazyLoader",
    "MemoryGuard",
    "build_gradio_ui",
    "create_gradio_api_app",
    "create_gradio_app",
]
