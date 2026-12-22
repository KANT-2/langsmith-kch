"""구조화 JSON 로그 + 요청 ID.

- 요청마다 ``X-Request-Id``(없으면 ``vr-<hex>``)를 만들어 응답 헤더와 모든 로그 줄에 넣는다.
- 로그 한 줄은 JSON 객체 하나다: ``{"ts","level","service","event","request_id",...}``.
- 비밀 값(토큰·오디오 본문)은 로그에 남기지 않는다.
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
from datetime import UTC, datetime

SERVICE_NAME = "ttedon-voice-server"

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "voice_server_request_id", default="-"
)
_LOGGER_NAME = "voice_server"
_configured = False


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def set_request_id(value: str) -> contextvars.Token[str]:
    return request_id_var.set(value)


def reset_request_id(token: contextvars.Token[str]) -> None:
    request_id_var.reset(token)


def current_request_id() -> str:
    return request_id_var.get()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": utc_now_iso(),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "event": getattr(record, "event", None) or record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
        }
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            payload.update({k: v for k, v in extra.items() if k not in ("token", "authorization")})
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    """루트가 아니라 ``voice_server`` 로거에 JSON 핸들러 하나만 붙인다(중복 방지)."""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    if _configured:
        return
    if not any(getattr(h, "_voice_server_json", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        handler._voice_server_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    logger.propagate = False
    _configured = True


def log_event(event: str, *, level: int = logging.INFO, **fields) -> None:
    logger = logging.getLogger(_LOGGER_NAME)
    logger.log(
        level, event, extra={"event": event, "fields": fields, "request_id": current_request_id()}
    )


class Timer:
    """``with Timer() as t: ...`` → ``t.ms`` 경과 밀리초."""

    def __enter__(self) -> Timer:
        self._start = time.perf_counter()
        self.ms = 0.0
        return self

    def __exit__(self, *exc) -> None:
        self.ms = round((time.perf_counter() - self._start) * 1000.0, 1)
