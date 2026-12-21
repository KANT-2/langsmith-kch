"""음성 에이전트 API (Wave 4 / 07).

- POST /api/voice/transcribe   오디오 업로드 → 텍스트 (STT)
- POST /api/voice/briefing     오늘/이번 주 브리핑 · 알림 요약 대본 + TTS 오디오
- POST /api/agent/chat         자연어 질의 → 읽기 도구(passes·cases·notifications) + 확인 카드

실패를 성공처럼 보이지 않게 한다.
- 실제 STT·TTS 호출 실패 → 502 stt_failed / tts_failed (가짜 전사·무음으로 대체하지 않음)
- 운영(https 쿠키 또는 PRODUCTION_MODE)인데 OPENAI_API_KEY가 없음 → 503 voice_not_configured.
  로컬·테스트는 지금처럼 stub(provider="stub")으로 돌고, 화면은 provider로 시험 모드를 구분한다
- 음성 인식·음성 브리핑(TTS)은 세션마다 한 시간에 VOICE_MAX_REQUESTS_PER_HOUR번 → 넘으면 429
"""

import base64
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from app.approval.store import now
from app.config import get_settings
from app.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    VoiceBriefingRequest,
    VoiceBriefingResponse,
    VoiceTranscription,
)
from app.usage.service_budget import ServiceBudgetExceeded
from app.voice import assistant, audio, briefing
from app.voice.provider import make_voice_provider

from .deps import Store

router = APIRouter(prefix="/api", tags=["voice"])


KIND_VOICE_USAGE = "voice_usage"
DOC_VOICE_USAGE = "hourly"


def _provider(request: Request):
    return getattr(request.app.state, "voice_provider", None) or make_voice_provider(get_settings())


def _is_production(settings: Any) -> bool:
    return bool(
        getattr(settings, "production_mode", False)
        or getattr(settings, "session_cookie_secure", False)
    )


def _not_configured(provider: Any, settings: Any) -> JSONResponse | None:
    """운영에서 stub(키 없음)으로 답하지 않는다. 로컬·테스트는 stub 허용."""
    if getattr(provider, "name", "") == "stub" and _is_production(settings):
        return JSONResponse(
            {
                "error": "voice_not_configured",
                "detail": "음성 기능이 아직 설정되지 않았어요. 글로 입력해 주세요",
            },
            status_code=503,
        )
    return None


def _take_voice_budget(store, settings: Any, moment: datetime) -> JSONResponse | None:
    """세션마다 한 시간 창. 확인과 증가를 한 잠금 안에서 해서 동시에 와도 한도를 넘지 않는다."""
    limit = int(getattr(settings, "voice_max_requests_per_hour", 60))
    with store.lock:
        hit = store.get_doc(KIND_VOICE_USAGE, DOC_VOICE_USAGE)
        start, used = moment, 0
        if hit is not None:
            try:
                prev = datetime.fromisoformat(str(hit[1].get("window_start")))
                if prev.tzinfo is not None and 0 <= (moment - prev).total_seconds() < 3600:
                    start, used = prev, int(hit[1].get("requests", 0))
            except (TypeError, ValueError):
                pass
        budget = {"requests_used": used, "requests_limit": limit}
        if used + 1 > limit:
            return JSONResponse(
                {
                    "error": "voice_budget_exceeded",
                    "detail": (
                        f"음성은 한 시간에 {limit}번까지 쓸 수 있어요. 잠시 뒤 다시 해 주세요"
                    ),
                    "budget": budget,
                },
                status_code=429,
            )
        store.put_doc(
            KIND_VOICE_USAGE,
            DOC_VOICE_USAGE,
            {
                "window_start": start.isoformat(),
                "requests": used + 1,
                "updated_at": moment.isoformat(),
            },
        )
    return None


@router.post("/voice/transcribe", response_model=VoiceTranscription)
async def transcribe(request: Request, store: Store, file: Annotated[UploadFile, File()]):
    """multipart 오디오 1개 (wav·mp3·m4a·webm·ogg). 크기·확장자·매직 바이트를 검증한다."""
    settings = get_settings()
    max_bytes = int(
        getattr(request.app.state, "voice_max_upload_bytes", settings.voice_max_upload_bytes)
    )
    data = await file.read(max_bytes + 1)
    try:
        filename, content_type, family = audio.validate_upload(
            file.filename, file.content_type, data, max_bytes
        )
    except audio.AudioRejected as e:
        return JSONResponse({"error": e.code, "detail": e.detail}, status_code=e.status)
    provider = _provider(request)
    blocked = _not_configured(provider, settings) or _take_voice_budget(store, settings, now())
    if blocked is not None:
        return blocked
    try:
        result = provider.transcribe(data, content_type, filename, family=family)
    except ServiceBudgetExceeded:
        raise  # 서비스 전체 한도는 502가 아니라 429 (main.py 핸들러)
    except Exception:  # noqa: BLE001 — VoiceProviderError 포함 provider 오류는 502
        return JSONResponse(
            {"error": "stt_failed", "detail": "음성을 글자로 바꾸지 못했어요"}, status_code=502
        )
    return VoiceTranscription(
        transcript=result.transcript,
        duration_s=round(float(result.duration_s), 2),
        provider=result.provider,
        filename=filename,
        content_type=content_type,
        size_bytes=len(data),
        format=family,
        language=result.language,
        warning=result.warning,
    )


@router.post("/voice/briefing", response_model=VoiceBriefingResponse)
def voice_briefing(request: Request, store: Store, body: VoiceBriefingRequest | None = None):
    """오늘/이번 주 브리핑 또는 알림 요약 대본을 만들고 TTS로 읽어 준다."""
    body = body or VoiceBriefingRequest()
    if body.response_format == "audio" and not body.include_audio:
        return JSONResponse(
            {
                "error": "audio_disabled",
                "detail": "오디오를 받으려면 include_audio가 true여야 해요",
            },
            status_code=422,
        )
    if body.script is not None:
        script = body.script.strip()
        item_count = 0
    else:
        built = briefing.build_briefing(store, body.scope, body.focus)
        script = built["script"]
        item_count = int(built["item_count"])
    provider = _provider(request)
    speech = None
    if body.include_audio:
        settings = get_settings()
        blocked = _not_configured(provider, settings) or _take_voice_budget(store, settings, now())
        if blocked is not None:
            return blocked
        try:
            speech = provider.synthesize(script, voice=body.voice)
        except ServiceBudgetExceeded:
            raise
        except Exception:  # noqa: BLE001 — VoiceProviderError 포함
            return JSONResponse(
                {"error": "tts_failed", "detail": "음성을 만들지 못했어요"}, status_code=502
            )
    if body.response_format == "audio":
        assert speech is not None  # 위에서 막았다
        return Response(
            content=speech.audio,
            media_type=speech.content_type,
            headers={
                "X-Voice-Provider": speech.provider,
                "X-Briefing-Items": str(item_count),
                "Cache-Control": "no-store",
            },
        )
    return VoiceBriefingResponse(
        scope=body.scope,
        focus=body.focus,
        script=script,
        provider=speech.provider if speech is not None else getattr(provider, "name", "stub"),
        audio_content_type=speech.content_type if speech is not None else None,
        audio_base64=(
            base64.b64encode(speech.audio).decode("ascii") if speech is not None else None
        ),
        audio_size_bytes=len(speech.audio) if speech is not None else 0,
        item_count=item_count,
        generated_at=now(),
        warning=speech.warning if speech is not None else None,
    )


@router.post("/agent/chat", response_model=AgentChatResponse)
def agent_chat(store: Store, body: AgentChatRequest):
    """자연어 질의. 읽기 도구만 호출하고, 변경은 확인 카드, 외부 발송·결제는 차단한다."""
    settings = get_settings()
    try:
        return assistant.run_chat(
            store,
            body.message,
            channel=body.channel,
            pass_id=body.pass_id,
            settings=settings,
        )
    except assistant.ChatBudgetExceeded as e:
        return JSONResponse(
            {"error": e.code, "detail": e.detail, "budget": e.budget}, status_code=429
        )
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        return JSONResponse({"error": "invalid_message", "detail": str(e)}, status_code=422)
