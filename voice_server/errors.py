"""voice_server 오류 계약.

모든 오류 응답은 ``{"error": 코드, "detail": 설명, "request_id": ...}`` 모양이고,
음성 합성·전사 실패에는 화면이 다음에 쓸 대체 경로(``fallback_chain``)를 함께 적는다.
- ``fallback_chain``: 합성 → ``["browser_tts","text"]``, 전사 → ``["browser_stt","text"]``
  (voice_server가 실패하면 백엔드가 502를 돌려주고 화면은 브라우저 음성 → 글로 내려간다)
"""

from __future__ import annotations

FALLBACK_TTS = ("browser_tts", "text")
FALLBACK_STT = ("browser_stt", "text")


class VoiceServerError(Exception):
    """기본 오류. HTTP 상태·코드·대체 경로를 함께 들고 다닌다."""

    status_code = 500

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        status_code: int | None = None,
        fallback_chain: tuple[str, ...] | list[str] | None = None,
        extra: dict | None = None,
        retry_after_s: int | None = None,
    ) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        self.fallback_chain = list(fallback_chain) if fallback_chain is not None else None
        self.extra = dict(extra or {})
        self.retry_after_s = retry_after_s

    def as_body(self, request_id: str) -> dict:
        body: dict = {"error": self.code, "detail": self.detail, "request_id": request_id}
        if self.fallback_chain is not None:
            body["fallback_chain"] = self.fallback_chain
        if self.retry_after_s is not None:
            body["retry_after_s"] = self.retry_after_s
        body.update(self.extra)
        return body


class EngineError(VoiceServerError):
    """모델 로드·추론 실패. unavailable=503, failed=502."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        status_code: int | None = None,
        stage: str = "tts",
        engine: str = "",
        oom_hint: bool = False,
        fallback_chain: tuple[str, ...] | list[str] | None = None,
        extra: dict | None = None,
    ) -> None:
        if status_code is None:
            status_code = (
                503 if code.endswith("unavailable") or code.endswith("_not_installed") else 502
            )
        default_chain = FALLBACK_TTS if stage == "tts" else FALLBACK_STT
        merged = dict(extra or {})
        if engine:
            merged.setdefault("engine", engine)
        if oom_hint:
            merged.setdefault("oom_hint", True)
            merged.setdefault(
                "detail_hint",
                "메모리 부족(OOM). RAM 4GB 이상 또는 GPU(T4 16GB)에서 다시 시도해 주세요",
            )
        super().__init__(
            code,
            detail,
            status_code=status_code,
            fallback_chain=default_chain if fallback_chain is None else fallback_chain,
            extra=merged,
        )
        self.stage = stage
        self.engine = engine


class GateBusy(VoiceServerError):
    """대기열까지 꽉 참 → 429."""

    def __init__(
        self,
        detail: str = "음성 서버가 다른 요청을 처리 중이에요",
        *,
        retry_after_s: int = 2,
        stage: str = "tts",
    ):
        super().__init__(
            "voice_server_busy",
            detail,
            status_code=429,
            fallback_chain=FALLBACK_STT if stage == "stt" else FALLBACK_TTS,
            retry_after_s=retry_after_s,
        )


class GateTimeout(VoiceServerError):
    """대기열에서 기다리다 시간 초과 → 503."""

    def __init__(
        self,
        detail: str = "음성 서버 대기 시간이 길어졌어요",
        *,
        retry_after_s: int = 5,
        stage: str = "tts",
    ):
        super().__init__(
            "voice_server_queue_timeout",
            detail,
            status_code=503,
            fallback_chain=FALLBACK_STT if stage == "stt" else FALLBACK_TTS,
            retry_after_s=retry_after_s,
        )


class RequestTimeout(VoiceServerError):
    """요청 처리 시간 초과 → 504."""

    def __init__(self, detail: str = "음성 처리 시간이 제한을 넘었어요", *, stage: str = "tts"):
        super().__init__(
            "voice_server_timeout",
            detail,
            status_code=504,
            fallback_chain=FALLBACK_TTS if stage == "tts" else FALLBACK_STT,
        )
