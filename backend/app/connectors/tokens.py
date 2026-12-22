"""사용자별 외부 연결 토큰 저장 (Wave 4 / 08).

- 저장 위치: 세션(사용자) 저장소의 docs(kind=`connector_token`, doc_id=provider)
- 액세스·리프레시 토큰은 암호화해서만 저장한다 (표준 라이브러리 HMAC-SHA256 스트림 + HMAC 태그)
- 응답·로그에는 마스킹된 값(``ya29…9f2c``)만 보여 준다. 복호화는 서버 내부 호출에만 쓴다
- 키는 ``CONNECTOR_TOKEN_KEY`` → 없으면 ``GOOGLE_OAUTH_CLIENT_SECRET`` → 로컬 고정 키 순서.
  단 운영(PRODUCTION_MODE)에서는 ``CONNECTOR_TOKEN_KEY``(32바이트 이상, OAuth 비밀과 다름)만 쓰고,
  없으면 저장·복호화를 거절한다 (대체 키·평문 저장 없음)
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

TOKEN_KIND = "connector_token"
ALG = "hmac-sha256-stream-v1"
_SALT = b"kch-connector-token-v1"
_LOCAL_FALLBACK_KEY = "kch-local-connector-key"


@dataclass
class TokenBundle:
    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    scopes: list[str] = field(default_factory=list)
    expires_at: datetime | None = None
    connected_at: datetime | None = None


class ConnectorKeyMissing(RuntimeError):
    """운영에서 연결 토큰 암호화 키가 없거나 약함 → 503 (토큰을 저장·사용하지 않는다)."""


def connector_key(settings: Any) -> str:
    key = (getattr(settings, "connector_token_key", "") or "").strip()
    secret = (getattr(settings, "google_oauth_client_secret", "") or "").strip()
    if getattr(settings, "production_mode", False):
        if len(key.encode("utf-8")) < 32 or key == secret:
            raise ConnectorKeyMissing("CONNECTOR_TOKEN_KEY required in production")
        return key
    if key:
        return key
    if secret:
        return secret
    return _LOCAL_FALLBACK_KEY


def _derive(key_material: str) -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac("sha256", key_material.encode("utf-8"), _SALT, 120_000, dklen=64)
    return dk[:32], dk[32:]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def encrypt(plaintext: str, key_material: str) -> dict[str, str]:
    """인증 암호문 한 덩어리. 같은 값도 매번 다른 nonce로 다르게 나온다."""
    enc_key, mac_key = _derive(key_material)
    nonce = secrets.token_bytes(16)
    data = plaintext.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream, strict=True))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return {
        "alg": ALG,
        "nonce": nonce.hex(),
        "ciphertext": ciphertext.hex(),
        "tag": tag.hex(),
    }


def decrypt(blob: dict[str, Any], key_material: str) -> str:
    if not isinstance(blob, dict) or blob.get("alg") != ALG:
        raise ValueError("지원하지 않는 토큰 암호문 형식")
    try:
        nonce = bytes.fromhex(str(blob["nonce"]))
        ciphertext = bytes.fromhex(str(blob["ciphertext"]))
        tag = bytes.fromhex(str(blob["tag"]))
    except (KeyError, ValueError) as e:
        raise ValueError("토큰 암호문이 손상됐어요") from e
    enc_key, mac_key = _derive(key_material)
    expected = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("토큰 암호문 검증 실패")
    stream = _keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream, strict=True)).decode("utf-8")


def mask_token(token: str | None) -> str | None:
    """원문을 응답에 절대 넣지 않는다. 앞 4·뒤 4글자만 남긴다."""
    if not token:
        return None
    if len(token) < 16:  # 짧은 비밀은 앞뒤 8글자만으로도 대부분이 드러난다
        return "••••"
    return f"{token[:4]}…{token[-4:]}"


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _from_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def save_token(store, provider: str, bundle: TokenBundle, key_material: str) -> None:
    moment = bundle.connected_at or datetime.now(UTC)
    body: dict[str, Any] = {
        "provider": provider,
        "access_encrypted": encrypt(bundle.access_token, key_material),
        "refresh_encrypted": (
            encrypt(bundle.refresh_token, key_material) if bundle.refresh_token else None
        ),
        "token_masked": mask_token(bundle.access_token),
        "token_type": bundle.token_type or "Bearer",
        "scopes": list(bundle.scopes),
        "connected_at": _to_iso(moment),
        "expires_at": _to_iso(bundle.expires_at),
        "has_refresh_token": bool(bundle.refresh_token),
        "reauth_required": False,
        "reauth_reason": None,
    }
    with store.lock:
        store.put_doc(TOKEN_KIND, provider, body)


def load_token(store, provider: str, key_material: str) -> TokenBundle | None:
    """저장된 토큰을 복호화해 돌려준다. 없거나 손상됐으면 None."""
    hit = store.get_doc(TOKEN_KIND, provider)
    if hit is None:
        return None
    body = hit[1]
    try:
        access = decrypt(body["access_encrypted"], key_material)
        refresh = (
            decrypt(body["refresh_encrypted"], key_material)
            if body.get("refresh_encrypted")
            else None
        )
    except (KeyError, ValueError):
        return None
    return TokenBundle(
        access_token=access,
        refresh_token=refresh,
        token_type=str(body.get("token_type") or "Bearer"),
        scopes=[str(s) for s in body.get("scopes") or []],
        expires_at=_from_iso(body.get("expires_at")),
        connected_at=_from_iso(body.get("connected_at")),
    )


def token_status(store, provider: str, *, now: datetime | None = None) -> dict[str, Any]:
    """응답용 상태 (마스킹 값만). 저장된 문서에 토큰 원문은 없다."""
    hit = store.get_doc(TOKEN_KIND, provider)
    if hit is None:
        return {"provider": provider, "connected": False}
    body = hit[1]
    expires_at = _from_iso(body.get("expires_at"))
    moment = now or datetime.now(UTC)
    expired = expires_at is not None and expires_at <= moment
    return {
        "provider": provider,
        "connected": True,
        "scopes": [str(s) for s in body.get("scopes") or []],
        "connected_at": body.get("connected_at"),
        "expires_at": body.get("expires_at"),
        "token_masked": body.get("token_masked"),
        "has_refresh_token": bool(body.get("has_refresh_token")),
        "needs_reauth": bool(
            (expired and not body.get("has_refresh_token")) or body.get("reauth_required")
        ),
        "reauth_reason": body.get("reauth_reason"),
    }


def mark_reauth(store, provider: str, reason: str = "refresh_failed") -> bool:
    """토큰을 지우지 않고 '다시 연결 필요' 표시만 남긴다 (사용자가 재연결할 수 있게).

    권한이 철회·만료되면 Google이 invalid_grant를 돌려준다. 토큰을 지우면 status가
    not_connected로 보여 재인증 안내를 구분할 수 없으므로 reauth_required 를 세운다.
    """
    hit = store.get_doc(TOKEN_KIND, provider)
    if hit is None:
        return False
    body = dict(hit[1])
    body["reauth_required"] = True
    body["reauth_reason"] = reason
    body["reauth_at"] = datetime.now(UTC).isoformat()
    with store.lock:
        store.put_doc(TOKEN_KIND, provider, body, expected_version=None)
    return True


def delete_token(store, provider: str) -> bool:
    with store.lock:
        return store.delete_doc(TOKEN_KIND, provider)


def expires_soon(bundle: TokenBundle, *, now: datetime | None = None, skew_s: int = 60) -> bool:
    if bundle.expires_at is None:
        return False
    moment = now or datetime.now(UTC)
    return bundle.expires_at <= moment + timedelta(seconds=skew_s)
