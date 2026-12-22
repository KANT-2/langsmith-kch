"""GPT-6 Luna Vision 실제 지원 여부 확인(probe) 계약.

- dry-run(기본): 네트워크를 절대 타지 않고, 필요한 키·모델·요청 모양만 보여 준다.
  결과 상태는 `unverified`다 (호출하지 않았으므로 지원 여부를 모른다).
- live(`live=True`): 실제 키가 있을 때만 OpenAI API에 두 단계로 확인한다.
  1) `GET /v1/models` 목록에 모델이 있는지
  2) 아주 작은 테스트 이미지로 `POST /v1/chat/completions` Vision 요청이 성공하는지
  둘 다 통과해야만 `supported`다. 키가 없으면 절대 호출하지 않고 `unverified`.
- 어떤 경우에도 호출하지 않은 것을 `supported`로 적지 않는다.
"""

from __future__ import annotations

import base64
import json
import struct
import urllib.error
import urllib.request
import zlib
from datetime import UTC, datetime
from typing import Any

DEFAULT_BASE_URL = "https://api.openai.com/v1"

# 직접 HTTP로 보내는 요청이라 LangChain(`bounded_model` 등)처럼 자동 변환을 받지 못한다.
# 최신 모델(gpt-6-luna)은 `max_tokens`를 400으로 거절할 수 있어 `max_completion_tokens`를 쓴다.
# 이 값에는 생각 토큰도 들어가서 16으로는 답이 나오기 전에 끊길 수 있으므로 512로 둔다.
# `max_completion_tokens`를 모르는 예전 모델이 400으로 거절하면 `max_tokens`로 한 번 더 시도한다.
VISION_MAX_OUTPUT_TOKENS = 512
TOKEN_FIELD = "max_completion_tokens"
LEGACY_TOKEN_FIELD = "max_tokens"


def _tiny_png() -> bytes:
    """1x1 회색 PNG (실제 이미지 Vision 요청이 성립하는지 보는 최소 입력)."""
    width = height = 8
    raw = b"".join(b"\x00" + b"\xf0\xf0\xf0" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _open_json(opener, url: str, api_key: str, *, body: dict | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST" if body is not None else "GET",
    )
    try:
        with opener(req, timeout=30) as resp:  # noqa: S310
            status = int(getattr(resp, "status", 200) or 200)
            payload = json.loads(resp.read().decode("utf-8"))
            return status, payload
    except urllib.error.HTTPError as e:  # pragma: no cover - 실제 호출에서만
        try:
            raw = e.read().decode("utf-8", errors="ignore")
            payload = json.loads(raw) if raw else None
        except Exception:
            payload = None
        return int(e.code), payload or {"error": {"message": str(e)}}


def _vision_body(model: str, b64: str, token_field: str) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": "JSON 객체 하나만 답해."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": '이 이미지를 보고 {"ok": true} JSON만 답해.'},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64}"},
                    },
                ],
            },
        ],
        "response_format": {"type": "json_object"},
        token_field: VISION_MAX_OUTPUT_TOKENS,
    }


def _token_field_rejected(payload: Any, field: str) -> bool:
    """400 응답이 '그 출력 한도 이름은 이 모델에서 쓸 수 없다'는 뜻인지 본다."""
    if not isinstance(payload, dict):
        return False
    message = str((payload.get("error") or {}).get("message") or "").lower()
    words = ("unsupported", "not supported", "unrecognized", "unknown", "invalid")
    return field in message and any(w in message for w in words)


def probe_vision(
    api_key: str,
    model: str = "gpt-6-luna",
    *,
    live: bool = False,
    opener: Any = None,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Vision 지원 확인. 반환값의 `status`는 unverified|supported|unsupported|error 중 하나."""
    now = datetime.now(UTC).isoformat()
    base: dict[str, Any] = {
        "model": model,
        "checked_at": now,
        "key_configured": bool(api_key),
        "live_call": False,
        "verified": False,
        "status": "unverified",
        "reason": "",
        "steps": [],
        "dry_run": {
            "endpoint": f"{base_url}/chat/completions",
            "models_endpoint": f"{base_url}/models",
            "request_contract": {
                "model": model,
                "messages": [
                    {"role": "system", "content": "JSON only"},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "..."},
                            {
                                "type": "image_url",
                                "image_url": {"url": "data:image/png;base64,<...>"},
                            },
                        ],
                    },
                ],
                "response_format": {"type": "json_object"},
                "max_completion_tokens": VISION_MAX_OUTPUT_TOKENS,
            },
            "note": "dry-run은 네트워크를 타지 않아요. 지원 여부는 미검증(unverified)으로 둬요.",
        },
    }
    if not api_key:
        base["reason"] = "OPENAI_API_KEY가 없어 호출하지 않았어요 (미검증)"
        return base
    if not live:
        base["reason"] = "실제 호출은 --live 옵션을 줘야 해요 (dry-run, 미검증)"
        return base

    open_fn = opener or urllib.request.urlopen
    base["live_call"] = True

    # 1) 모델 목록 확인
    try:
        status, payload = _open_json(open_fn, f"{base_url}/models", api_key)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        base["status"] = "error"
        base["reason"] = f"모델 목록 조회 실패({type(e).__name__})"
        return base
    base["steps"].append({"step": "models_list", "http_status": status})
    ids = (
        [str(m.get("id")) for m in (payload or {}).get("data", []) if isinstance(m, dict)]
        if isinstance(payload, dict)
        else []
    )
    if status in (401, 403):
        base["status"] = "error"
        base["reason"] = f"인증 실패(HTTP {status}) — 키 권한을 확인해 주세요"
        return base
    if status != 200:
        base["status"] = "error"
        base["reason"] = f"모델 목록 조회 실패(HTTP {status})"
        return base
    if model not in ids:
        base["status"] = "unsupported"
        base["reason"] = f"모델 목록에 {model}이(가) 없어요"
        return base

    # 2) 최소 Vision 요청
    b64 = base64.b64encode(_tiny_png()).decode("ascii")
    token_field = TOKEN_FIELD
    try:
        status2, payload2 = _open_json(
            open_fn,
            f"{base_url}/chat/completions",
            api_key,
            body=_vision_body(model, b64, token_field),
        )
        if status2 == 400 and _token_field_rejected(payload2, token_field):
            # 예전 모델은 max_completion_tokens를 모른다 → max_tokens로 한 번만 다시 보낸다
            token_field = LEGACY_TOKEN_FIELD
            status2, payload2 = _open_json(
                open_fn,
                f"{base_url}/chat/completions",
                api_key,
                body=_vision_body(model, b64, token_field),
            )
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        base["status"] = "error"
        base["reason"] = f"Vision 요청 실패({type(e).__name__})"
        return base
    base["steps"].append(
        {"step": "chat_completions_vision", "http_status": status2, "token_field": token_field}
    )
    if status2 != 200:
        base["status"] = "unsupported"
        detail = ""
        if isinstance(payload2, dict):
            detail = str((payload2.get("error") or {}).get("message") or "")[:200]
        base["reason"] = f"Vision 요청 거절(HTTP {status2}){': ' + detail if detail else ''}"
        return base
    try:
        content = payload2["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        ok = isinstance(parsed, dict)
    except Exception:
        ok = False
    if not ok:
        base["status"] = "unsupported"
        base["reason"] = "응답이 Vision JSON 계약과 달라요"
        return base
    base["status"] = "supported"
    base["verified"] = True
    base["reason"] = f"{model} Vision 호출이 실제로 성공했어요"
    return base


__all__ = ["probe_vision", "DEFAULT_BASE_URL"]
