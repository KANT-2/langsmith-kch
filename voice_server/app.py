"""voice_server FastAPI 앱 — 독립 음성 마이크로서비스.

엔드포인트
- ``POST /v1/transcribe``           Silero VAD 무음 게이트 + faster-whisper
- ``POST /v1/synthesize``           MeloTTS KR + (선택) OpenVoice V2 톤 변환 + 감정/속도 프리셋
- ``POST /v1/synthesize/stream``    문장별 합성 청크 NDJSON 스트리밍
- ``POST /v1/voices/reference``     캐릭터 기준 음성 등록(동의·권한 메타 필수)
- ``GET /v1/voices``                등록된 기준 음성 요약(오디오·경로 없음)
- ``GET /health/live``              살아 있음
- ``GET /health/ready``             모델 로드·캐시·메모리·콜드스타트(준비 중이면 503 warming_up)

운영 안정 장치
- ``/v1/*`` Bearer 토큰(``VOICE_SERVER_TOKEN``, ``compare_digest``). 비어 있으면 개발 모드(인증 끔).
- 동시 추론 제한(``asyncio.Semaphore``) + 대기열 초과 429 · 대기 시간 초과 503
- 요청 타임아웃 504 · OpenVoice 타임아웃은 MeloTTS 원본으로 자동 폴백
- 구조화 JSON 로그 + ``X-Request-Id``
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import secrets
import threading
import time
import wave
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse

from . import SERVICE_NAME, VERSION
from .config import VoiceServerConfig
from .engines import (
    FasterWhisperEngine,
    MeloTTSKrEngine,
    OpenVoiceEngine,
    SileroVadGate,
    SttService,
)
from .errors import (
    FALLBACK_STT,
    FALLBACK_TTS,
    VoiceServerError,
)
from .limits import ConcurrencyGate, peak_rss_mb, rss_mb, run_with_timeout
from .logging_utils import (
    Timer,
    configure_logging,
    current_request_id,
    log_event,
    reset_request_id,
    set_request_id,
)
from .pipeline import RECOVERY_CHAIN, Synthesizer, resolve_profile, split_sentences
from .profiles import EMOTIONS, PROFILE_KEYS
from .schemas import (
    ReferenceVoiceResponse,
    SynthesizeRequest,
    SynthesizeResponse,
    TranscribeResponse,
)
from .voices import ConsentError, ReferenceAudioError, ReferenceVoiceStore

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _valid_request_id(value: str) -> bool:
    return bool(value and REQUEST_ID_RE.match(value))


# ── 인증 ─────────────────────────────────────────────────────────────────────


async def require_token(
    request: Request, authorization: str | None = Header(default=None, alias="Authorization")
) -> None:
    """``VOICE_SERVER_TOKEN``이 있으면 ``Authorization: Bearer <토큰>``을 요구한다."""
    token = (getattr(request.app.state.config, "token", "") or "").strip()
    if not token:
        return
    supplied = ""
    if authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if not supplied or not secrets.compare_digest(supplied.encode("utf-8"), token.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail="음성 서버 토큰이 필요해요",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ── 오류 응답 ────────────────────────────────────────────────────────────────


def _error_response(err: VoiceServerError) -> JSONResponse:
    headers = {}
    if err.retry_after_s is not None:
        headers["Retry-After"] = str(int(err.retry_after_s))
    return JSONResponse(
        err.as_body(current_request_id()), status_code=err.status_code, headers=headers
    )


def _validation_body(exc: RequestValidationError) -> dict:
    items = []
    for err in exc.errors():
        items.append(
            {
                "loc": [str(p) for p in err.get("loc", [])],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
        )
    return {"error": "validation_error", "detail": items, "request_id": current_request_id()}


def _warming_error(stage: str) -> VoiceServerError:
    return VoiceServerError(
        "warming_up",
        "음성 모델을 준비 중이에요. 잠시 뒤 다시 시도해 주세요",
        status_code=503,
        fallback_chain=list(FALLBACK_STT if stage == "stt" else FALLBACK_TTS),
        retry_after_s=5,
        extra={"status": "warming_up", "stage": "cold_start"},
    )


def _ensure_ready(request: Request, *, stage: str) -> None:
    if bool(getattr(request.app.state, "warm", {}).get("warming")):
        raise _warming_error(stage)


# ── 라우터 ───────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/v1", dependencies=[Depends(require_token)])


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(
    request: Request,
    file: Annotated[UploadFile, File()],
    language: Annotated[str, Form()] = "ko",
) -> TranscribeResponse:
    cfg: VoiceServerConfig = request.app.state.config
    stt = request.app.state.stt
    _ensure_ready(request, stage="stt")
    data = await file.read(cfg.max_audio_bytes + 1)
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
    gate: ConcurrencyGate = request.app.state.gate
    async with gate.slot(cfg.queue_timeout_s, stage="stt"):
        vad_result = await asyncio.to_thread(stt.vad_gate, data)
        if vad_result.get("checked") and vad_result.get("speech") is False:
            duration = _wav_duration_s(data)
            elapsed = round((time.perf_counter() - started) * 1000.0, 1)
            log_event(
                "transcribe.skipped_silence",
                backend=vad_result.get("backend"),
                vad_ms=elapsed,
                size_bytes=len(data),
            )
            return TranscribeResponse(
                transcript="",
                duration_s=duration,
                provider="voice_server",
                language=None,
                skipped_stt=True,
                vad=vad_result,
                model=getattr(getattr(stt, "whisper", None), "model_name", None),
                transcribe_ms=None,
                warning=None,
                request_id=current_request_id(),
            )
        result = await run_with_timeout(
            stt.transcribe,
            cfg.request_timeout_s,
            data,
            stage="stt",
            language=(language or cfg.stt_language)[:8],
        )
    elapsed = round((time.perf_counter() - started) * 1000.0, 1)
    log_event(
        "transcribe.done",
        chars=len(result.get("transcript") or ""),
        skipped_stt=False,
        vad_backend=(vad_result or {}).get("backend"),
        total_ms=elapsed,
        model=result.get("model"),
    )
    return TranscribeResponse(
        transcript=result.get("transcript") or "",
        duration_s=float(result.get("duration_s") or 0.0),
        provider="voice_server",
        language=result.get("language"),
        skipped_stt=False,
        vad=vad_result,
        model=result.get("model"),
        transcribe_ms=result.get("transcribe_ms"),
        warning=result.get("warning"),
        request_id=current_request_id(),
    )


def _wav_duration_s(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate = w.getframerate()
            return round(w.getnframes() / float(rate), 2) if rate > 0 else 0.0
    except (wave.Error, EOFError):
        return 0.0


def _resolve_or_422(body: SynthesizeRequest, cfg: VoiceServerConfig):
    try:
        return resolve_profile(
            profile=body.profile,
            emotion=body.emotion,
            style=body.style,
            default=cfg.profile_default,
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


def _check_text(text: str, cfg: VoiceServerConfig) -> str:
    clean = (text or "").strip()
    if not clean:
        raise VoiceServerError(
            "empty_text",
            "읽을 문장이 비어 있어요",
            status_code=422,
            fallback_chain=list(FALLBACK_TTS),
        )
    if len(clean) > cfg.max_text_chars:
        raise VoiceServerError(
            "text_too_long",
            f"한 번에 {cfg.max_text_chars}자까지 합성할 수 있어요",
            status_code=422,
            fallback_chain=list(FALLBACK_TTS),
            extra={"max_chars": cfg.max_text_chars},
        )
    return clean


@router.post("/synthesize", response_model=SynthesizeResponse)
async def synthesize(body: SynthesizeRequest, request: Request) -> SynthesizeResponse:
    cfg: VoiceServerConfig = request.app.state.config
    _ensure_ready(request, stage="tts")
    text = _check_text(body.text, cfg)
    resolved = _resolve_or_422(body, cfg)
    synth: Synthesizer = request.app.state.synth
    gate: ConcurrencyGate = request.app.state.gate
    async with gate.slot(cfg.queue_timeout_s, stage="tts"):
        outcome = await run_with_timeout(
            synth.synthesize,
            cfg.request_timeout_s,
            text,
            stage="tts",
            resolved=resolved,
            reference_voice_id=body.reference_voice_id,
            openvoice_mode=body.openvoice,
        )
    audio: bytes = outcome.pop("audio")
    log_event(
        "synthesize.done",
        chars=len(text),
        engine=outcome.get("engine"),
        voice_profile=(outcome.get("voice_profile") or {}).get("key"),
        openvoice_applied=(outcome.get("openvoice") or {}).get("applied"),
        warning=outcome.get("warning"),
        total_ms=outcome.get("total_ms"),
        voice=body.voice,
    )
    return SynthesizeResponse(
        audio_base64=base64.b64encode(audio).decode("ascii"),
        request_id=current_request_id(),
        **outcome,
    )


@router.post("/synthesize/stream")
async def synthesize_stream(body: SynthesizeRequest, request: Request):
    """문장별 합성 청크를 NDJSON 한 줄씩 흘려보낸다 (meta → audio_chunk… → done/error)."""
    cfg: VoiceServerConfig = request.app.state.config
    _ensure_ready(request, stage="tts")
    text = _check_text(body.text, cfg)
    resolved = _resolve_or_422(body, cfg)
    chunks = split_sentences(
        text, max_chars=cfg.stream_chunk_chars, max_chunks=cfg.stream_max_chunks
    )
    if not chunks:
        raise VoiceServerError(
            "empty_text",
            "읽을 문장이 비어 있어요",
            status_code=422,
            fallback_chain=list(FALLBACK_TTS),
        )
    synth: Synthesizer = request.app.state.synth
    gate: ConcurrencyGate = request.app.state.gate
    await gate.acquire(cfg.queue_timeout_s, stage="tts")  # 꽉 차면 응답 시작 전에 429/503
    stream_id = f"vs-{secrets.token_hex(6)}"
    request_id = current_request_id()
    released = False

    def release() -> None:
        nonlocal released
        if not released:
            released = True
            gate.release()

    def line(payload: dict) -> str:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"

    async def gen():
        audio_chunks = 0
        engine_last: str | None = None
        first_warning: str | None = None
        cancelled = False
        try:
            yield line(
                {
                    "type": "meta",
                    "stream_id": stream_id,
                    "provider": "voice_server",
                    "contract_version": "voice-server-stream-v1",
                    "voice_profile": resolved.as_dict(),
                    "chunks": len(chunks),
                    "content_type": "audio/wav",
                    "fallback_chain": list(RECOVERY_CHAIN),
                    "request_id": request_id,
                }
            )
            for idx, chunk in enumerate(chunks):
                if await request.is_disconnected():
                    cancelled = True
                    break
                try:
                    outcome = await run_with_timeout(
                        synth.synthesize,
                        cfg.request_timeout_s,
                        chunk,
                        stage="tts",
                        resolved=resolved,
                        reference_voice_id=body.reference_voice_id,
                        openvoice_mode=body.openvoice,
                    )
                except VoiceServerError as err:
                    yield line(
                        {
                            "type": "error",
                            "index": idx,
                            "error": err.code,
                            "detail": err.detail,
                            "fallback_chain": err.fallback_chain or list(FALLBACK_TTS),
                            "request_id": request_id,
                        }
                    )
                    break
                except Exception as e:  # noqa: BLE001 — 스트림 중 예기치 않은 오류
                    yield line(
                        {
                            "type": "error",
                            "index": idx,
                            "error": "tts_failed",
                            "detail": type(e).__name__,
                            "fallback_chain": list(FALLBACK_TTS),
                            "request_id": request_id,
                        }
                    )
                    break
                audio: bytes = outcome.pop("audio")
                engine_last = outcome.get("engine")
                if outcome.get("warning") and first_warning is None:
                    first_warning = outcome["warning"]
                audio_chunks += 1
                yield line(
                    {
                        "type": "audio_chunk",
                        "index": idx,
                        "text": chunk,
                        "audio_base64": base64.b64encode(audio).decode("ascii"),
                        "content_type": outcome.get("content_type", "audio/wav"),
                        "provider": "voice_server",
                        "engine": outcome.get("engine"),
                        "duration_s": outcome.get("duration_s"),
                        "sample_rate": outcome.get("sample_rate"),
                        "openvoice": outcome.get("openvoice"),
                        "warning": outcome.get("warning"),
                        "request_id": request_id,
                    }
                )
            log_event(
                "synthesize.stream.done",
                stream_id=stream_id,
                chunks=len(chunks),
                audio_chunks=audio_chunks,
                engine=engine_last,
                cancelled=cancelled,
            )
            yield line(
                {
                    "type": "done",
                    "stream_id": stream_id,
                    "chunks": len(chunks),
                    "audio_chunks": audio_chunks,
                    "engine": engine_last,
                    "engine_chain": ["melotts"]
                    + (["openvoice"] if engine_last == "melotts+openvoice" else []),
                    "fallback_chain": list(RECOVERY_CHAIN),
                    "warning": first_warning,
                    "cancelled": cancelled,
                    "request_id": request_id,
                }
            )
        finally:
            release()

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "X-Voice-Stream-Id": stream_id,
    }
    return StreamingResponse(gen(), media_type="application/x-ndjson", headers=headers)


@router.post("/voices/reference", response_model=ReferenceVoiceResponse, status_code=201)
async def register_reference_voice(
    request: Request,
    voice_id: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    consent_confirmed: Annotated[bool, Form()] = False,
    owner: Annotated[str, Form()] = "",
    license: Annotated[str, Form()] = "",  # noqa: A002 — 외부 계약 필드 이름
    purpose: Annotated[str, Form()] = "",
) -> ReferenceVoiceResponse:
    """캐릭터 기준 음성 등록 — 동의·권한 4개(consent_confirmed·owner·license·purpose) 필수."""
    cfg: VoiceServerConfig = request.app.state.config
    store: ReferenceVoiceStore = request.app.state.voices
    data = await file.read(cfg.reference_max_bytes + 1)
    try:
        ref = store.register(
            voice_id,
            data,
            consent_confirmed=consent_confirmed,
            owner=owner,
            license=license,
            purpose=purpose,
            max_bytes=cfg.reference_max_bytes,
        )
    except ConsentError as e:
        log_event(
            "voices.reference.rejected",
            level=30,
            code=e.code,
            missing=e.missing,
            voice_id=(voice_id or "")[:64],
        )
        raise VoiceServerError(
            e.code,
            e.detail,
            status_code=422,
            extra={"missing": e.missing},
        ) from e
    except ReferenceAudioError as e:
        log_event(
            "voices.reference.rejected",
            level=30,
            code=e.code,
            voice_id=(voice_id or "")[:64],
        )
        raise VoiceServerError(e.code, e.detail, status_code=e.status_code) from e
    log_event(
        "voices.reference.registered",
        voice_id=ref.voice_id,
        license=ref.license,
        size_bytes=ref.size_bytes,
        duration_s=ref.duration_s,
    )
    return ReferenceVoiceResponse(
        voice_id=ref.voice_id,
        stored=True,
        consent_confirmed=True,
        owner=ref.owner,
        license=ref.license,
        purpose=ref.purpose,
        audio_sha256=ref.sha256,
        size_bytes=ref.size_bytes,
        sample_rate=ref.sample_rate,
        duration_s=ref.duration_s,
        created_at=ref.created_at,
        request_id=current_request_id(),
    )


@router.get("/voices")
def list_reference_voices(request: Request) -> dict[str, Any]:
    store: ReferenceVoiceStore = request.app.state.voices
    return {"voices": store.list(), "count": len(store.list()), "request_id": current_request_id()}


# ── 앱 조립 ──────────────────────────────────────────────────────────────────


def start_preload(app: FastAPI) -> None:
    """``PRELOAD_MODELS`` 대상 모델을 백그라운드 스레드로 미리 불러온다.

    로딩이 끝나기 전까지 ``/health/ready``는 503 ``warming_up``이고 ``/v1/*``도 503을 준다.
    한 모델이 실패해도 나머지를 계속 불러오고 실패를 ``warm.errors``에 남긴다(정직 표시).
    """
    cfg: VoiceServerConfig = app.state.config
    warm: dict[str, Any] = app.state.warm
    targets = list(cfg.resolved_preload())
    warm["preload"] = targets
    warm["errors"] = {}
    warm["loaded"] = {}
    warm["loading"] = None
    if not targets:
        warm["warming"] = False
        warm["finished_at"] = time.time()
        return
    warm["warming"] = True
    warm["started_at"] = time.time()
    warm["finished_at"] = None

    def worker() -> None:
        try:
            for target in targets:
                warm["loading"] = target
                try:
                    if target == "stt":
                        app.state.stt.load()
                    elif target == "tts":
                        app.state.tts.load()
                    elif target == "openvoice":
                        app.state.synth.load_openvoice()
                    warm["loaded"][target] = True
                    log_event(
                        "preload.loaded",
                        target=target,
                        rss_mb=rss_mb(),
                        elapsed_ms=round((time.time() - float(warm["started_at"])) * 1000.0, 1),
                    )
                except Exception as e:  # noqa: BLE001 — 실패는 health에 남기고 계속
                    warm["errors"][target] = {
                        "code": getattr(e, "code", type(e).__name__),
                        "detail": str(getattr(e, "detail", e))[:300],
                        "rss_mb": rss_mb(),
                    }
                    log_event(
                        "preload.failed",
                        level=40,
                        target=target,
                        code=warm["errors"][target]["code"],
                        detail=warm["errors"][target]["detail"],
                    )
        finally:
            warm["loading"] = None
            warm["finished_at"] = time.time()
            warm["warming"] = False  # 마지막에 바꿔야 ready 응답에 완료 시각이 빠지지 않는다
            log_event(
                "preload.finished",
                loaded=list(warm["loaded"]),
                errors=list(warm["errors"]),
                rss_mb=rss_mb(),
            )

    thread = threading.Thread(target=worker, name="voice-server-preload", daemon=True)
    warm["thread"] = thread
    thread.start()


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


def _health_ready_body(request: Request) -> tuple[dict[str, Any], int]:
    app = request.app
    cfg: VoiceServerConfig = app.state.config
    warm: dict[str, Any] = app.state.warm
    # 로딩 스레드가 응답을 만드는 도중에 값을 바꿀 수 있어 한 번만 읽는다
    warming = bool(warm.get("warming"))
    stt = app.state.stt
    whisper = getattr(stt, "whisper", stt)
    engines = {
        "stt": _engine_status(whisper),
        "vad": _engine_status(getattr(stt, "vad", SileroVadGate(enabled=cfg.vad_enabled))),
        "tts": _engine_status(app.state.tts),
        "openvoice": _engine_status(app.state.openvoice),
    }
    cold_start = {
        "warming": warming,
        "preload": warm.get("preload") or [],
        "loading": warm.get("loading"),
        "loaded": warm.get("loaded") or {},
        "errors": warm.get("errors") or {},
        "started_at": warm.get("started_at"),
        "finished_at": warm.get("finished_at"),
    }
    body: dict[str, Any] = {
        "status": "warming_up" if warming else ("degraded" if warm.get("errors") else "ready"),
        "service": SERVICE_NAME,
        "version": VERSION,
        "warming": warming,
        "cold_start": cold_start,
        "engines": engines,
        "cache": cfg.cache_summary(),
        "memory": {"rss_mb": rss_mb(), "peak_rss_mb": peak_rss_mb()},
        "limits": app.state.gate.snapshot(),
        "auth_enabled": bool((cfg.token or "").strip()),
        "device": app.state.device,
        "openvoice_enabled": cfg.resolved_openvoice_mode(),
        "profile_default": cfg.profile_default,
        "request_id": current_request_id(),
    }
    return body, (503 if warming else 200)


def create_app(
    config: VoiceServerConfig | None = None,
    *,
    stt: Any = None,
    tts: Any = None,
    openvoice: Any = None,
    voices: ReferenceVoiceStore | None = None,
    gate: ConcurrencyGate | None = None,
    mutate_env: bool = True,
    run_preload: bool = True,
) -> FastAPI:
    """앱을 만든다. 테스트는 가짜 엔진을 주입한다(실제 모델 없이 엔드포인트·정책 검증)."""
    cfg = config or VoiceServerConfig.from_env()
    device = cfg.resolved_device()
    resolved_voices = voices or ReferenceVoiceStore(cfg.resolved_reference_dir())
    resolved_tts = (
        tts
        if tts is not None
        else MeloTTSKrEngine(device=device, cache_dir=cfg.resolved_melo_cache_dir())
    )
    resolved_openvoice = (
        openvoice
        if openvoice is not None
        else OpenVoiceEngine(checkpoints_dir=cfg.resolved_openvoice_checkpoints(), device=device)
    )
    resolved_stt = (
        stt
        if stt is not None
        else SttService(
            FasterWhisperEngine(
                model=cfg.stt_model,
                device=device,
                compute_type=cfg.resolved_compute_type(),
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
    synth = Synthesizer(
        resolved_tts,
        resolved_openvoice,
        resolved_voices,
        openvoice_enabled=cfg.openvoice_enabled,
        openvoice_timeout_s=cfg.openvoice_timeout_s,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(cfg.log_level)
        if mutate_env:
            cfg.apply_cache_env()
        if run_preload:
            start_preload(app)
        log_event(
            "server.start",
            host=cfg.host,
            port=cfg.port,
            device=app.state.device,
            preload=list(cfg.resolved_preload()),
            auth_enabled=bool((cfg.token or "").strip()),
            openvoice_enabled=cfg.resolved_openvoice_mode(),
        )
        yield

    app = FastAPI(title="떼돈 voice_server", version=VERSION, lifespan=lifespan)
    app.state.config = cfg
    app.state.stt = resolved_stt
    app.state.tts = resolved_tts
    app.state.openvoice = resolved_openvoice
    app.state.voices = resolved_voices
    app.state.synth = synth
    app.state.gate = gate or ConcurrencyGate(cfg.max_concurrency, cfg.max_queue)
    app.state.device = device
    app.state.warm = {
        "warming": False,
        "started_at": None,
        "finished_at": None,
        "loading": None,
        "preload": list(cfg.resolved_preload()),
        "loaded": {},
        "errors": {},
        "thread": None,
    }

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = (request.headers.get("x-request-id") or "").strip()
        request_id = incoming if _valid_request_id(incoming) else f"vr-{secrets.token_hex(8)}"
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

    @app.exception_handler(HTTPException)
    async def _http_error(request: Request, exc: HTTPException):
        code = {401: "unauthorized", 404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error"
        )
        body = {
            "error": code,
            "detail": str(exc.detail),
            "request_id": current_request_id(),
        }
        headers = dict(exc.headers or {})
        return JSONResponse(body, status_code=exc.status_code, headers=headers)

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

    @app.get("/")
    def index() -> dict[str, Any]:
        return {
            "service": SERVICE_NAME,
            "version": VERSION,
            "docs": "/docs",
            "endpoints": [
                "POST /v1/transcribe",
                "POST /v1/synthesize",
                "POST /v1/synthesize/stream",
                "POST /v1/voices/reference",
                "GET /v1/voices",
                "GET /health/live",
                "GET /health/ready",
            ],
        }

    @app.get("/health/live")
    def health_live() -> dict[str, Any]:
        return {
            "status": "alive",
            "service": SERVICE_NAME,
            "version": VERSION,
            "request_id": current_request_id(),
        }

    @app.get("/health/ready")
    def health_ready(request: Request):
        body, status_code = _health_ready_body(request)
        return JSONResponse(body, status_code=status_code)

    app.include_router(router)
    return app


# uvicorn voice_server.app:app · python -m voice_server
app = create_app()
