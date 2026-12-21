"""음성 에이전트 API (Wave 4 / 07).

- POST /api/voice/transcribe   오디오 업로드 → 텍스트 (STT)
- POST /api/voice/briefing     오늘/이번 주 브리핑 · 알림 요약 대본 + TTS 오디오
- POST /api/agent/chat         자연어 질의 → 읽기 도구(passes·cases·notifications) + 확인 카드
"""

import base64
from typing import Annotated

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
from app.voice import assistant, audio, briefing
from app.voice.provider import make_voice_provider

from .deps import Store

router = APIRouter(prefix="/api", tags=["voice"])


def _provider(request: Request):
    return getattr(request.app.state, "voice_provider", None) or make_voice_provider(get_settings())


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
    try:
        result = provider.transcribe(data, content_type, filename, family=family)
    except Exception:  # noqa: BLE001 — provider 내부 오류는 502로 정리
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
        try:
            speech = provider.synthesize(script, voice=body.voice)
        except Exception:  # noqa: BLE001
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
