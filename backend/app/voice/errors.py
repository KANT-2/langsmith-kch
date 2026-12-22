"""음성 API 오류 응답 계약 — 오류·중단·재시도를 화면이 같은 모양으로 처리한다.

기존 ``{"error", "detail"}``를 유지하고 아래를 더한다:
- ``stage``: 실패 지점 — upload · request · provider · stt · tts · chat · budget
- ``retryable``: 같은 요청을 다시 시도해 볼 만한가 (네트워크·일시 한도)
- ``retry_after_s``: 다시 시도까지 권장 대기(초). 없으면 None
- ``recover``: 화면이 다음에 할 수 있는 선택 (예: "browser_voice", "text", "retry")

중단·재시도 흐름:
- STT·TTS 일시 실패(502) → retryable=True, 화면은 1초 뒤 2회까지 재시도 후 브라우저 음성/글로 전환
- 한도 초과(429) → retryable=True + 남은 창 초 단위, 한도 안에서는 재시도 금지
- 설정 없음(503) → retryable=False, 브라우저 음성 또는 글로 바로 전환
"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

ERROR_CONTRACT = {
    "stt_failed": {
        "stage": "stt",
        "status": 502,
        "retryable": True,
        "retry_after_s": 1,
        "recover": ["retry", "browser_voice", "text"],
    },
    "tts_failed": {
        "stage": "tts",
        "status": 502,
        "retryable": True,
        "retry_after_s": 1,
        "recover": ["retry", "browser_voice", "text"],
    },
    "voice_local_unavailable": {
        "stage": "provider",
        "status": 503,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["browser_voice", "text"],
    },
    "voice_not_configured": {
        "stage": "provider",
        "status": 503,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["browser_voice", "text"],
    },
    "voice_budget_exceeded": {
        "stage": "budget",
        "status": 429,
        "retryable": True,
        "retry_after_s": None,
        "recover": ["retry_after_wait", "text"],
    },
    "request_budget_exceeded": {
        "stage": "chat",
        "status": 429,
        "retryable": True,
        "retry_after_s": None,
        "recover": ["retry_after_wait", "text"],
    },
    "token_budget_exceeded": {
        "stage": "chat",
        "status": 429,
        "retryable": True,
        "retry_after_s": None,
        "recover": ["retry_after_wait", "text"],
    },
    "audio_disabled": {
        "stage": "request",
        "status": 422,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["text"],
    },
    "invalid_voice": {
        "stage": "request",
        "status": 422,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["text"],
    },
    "invalid_message": {
        "stage": "chat",
        "status": 422,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["text"],
    },
    "partial_unsupported": {
        "stage": "provider",
        "status": 422,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["browser_voice", "text"],
    },
    "session_closed": {
        "stage": "request",
        "status": 401,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["text"],
    },
    "stream_not_found": {
        "stage": "stream",
        "status": 404,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["retry", "text"],
    },
    "stream_failed": {
        "stage": "stream",
        "status": 502,
        "retryable": True,
        "retry_after_s": 1,
        "recover": ["retry", "text"],
    },
    "voice_consent_required": {
        "stage": "provider",
        "status": 403,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["text"],
    },
    "stt_adapter_unavailable": {
        "stage": "provider",
        "status": 503,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["browser_voice", "text"],
    },
    "tts_adapter_unavailable": {
        "stage": "provider",
        "status": 503,
        "retryable": False,
        "retry_after_s": None,
        "recover": ["browser_voice", "text"],
    },
}


def error_contract() -> dict[str, Any]:
    return {k: dict(v) for k, v in ERROR_CONTRACT.items()}


def voice_error(
    code: str,
    detail: str,
    *,
    status_code: int | None = None,
    stage: str | None = None,
    retryable: bool | None = None,
    retry_after_s: int | None = None,
    recover: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    """통일된 오류 본문. 표에 없는 업로드 거절 코드는 호출자가 stage/status를 직접 준다."""
    spec = ERROR_CONTRACT.get(code, {})
    body: dict[str, Any] = {
        "error": code,
        "detail": detail,
        "stage": stage if stage is not None else spec.get("stage", "request"),
        "retryable": bool(retryable if retryable is not None else spec.get("retryable", False)),
        "retry_after_s": retry_after_s if retry_after_s is not None else spec.get("retry_after_s"),
        "recover": list(recover if recover is not None else spec.get("recover", ["text"])),
    }
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status_code or spec.get("status", 400))


def retry_after_from_window(moment, start) -> int:
    """한 시간 창의 남은 초 (최소 1, 최대 3600)."""
    try:
        elapsed = (moment - start).total_seconds()
    except Exception:  # noqa: BLE001
        return 3600
    return int(max(1, min(3600, 3600 - elapsed)))
