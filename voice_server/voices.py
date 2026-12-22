"""캐릭터 기준 음성 보관소 — 동의·권한 메타 필수, 안전한 저장.

기준 음성은 OpenVoice V2 ``ToneColorConverter``의 ``tgt_se``(목소리 색)를 뽑는 데만 쓴다.
그래서 **직접 녹음했거나 사용 권한을 문서로 확보한 음성만** 받는다.

- ``consent_confirmed``가 ``True``가 아니거나 ``owner``·``license``·``purpose``가 비면 거부한다.
- ``voice_id``는 ``^[a-z0-9][a-z0-9_-]{0,63}$``만 허용한다(경로 이동·한글·점 금지).
  저장 경로는 ``{root}/{voice_id}.wav`` 하나뿐이고, 요청이 준 파일 이름은 쓰지 않는다.
- WAV(PCM)만 받고(RIFF/WAVE 확인), 크기 제한·임시 파일→``os.replace`` 원자 쓰기·``0600`` 권한.
- 메타 ``{voice_id}.meta.json``에 sha256을 남겨 읽을 때 다시 확인한다(변조·교체 감지).
- 백엔드 ``adapters.OpenVoiceAdapter``가 읽는 ``<파일>.consent.json``도 같은 폴더에 쓴다.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

VOICE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

# 자신이 녹음했거나, 권한을 문서로 확보했거나, 자유 이용 라이선스인 경우만
LICENSES: dict[str, str] = {
    "self_recorded": "self_recorded",
    "licensed": "licensed",
    "written_consent": "licensed",
    "cc0": "licensed",
    "public_domain": "licensed",
}

MAX_FIELD_CHARS = 200


class ConsentError(Exception):
    """동의·권한 메타 누락·오류. code를 API가 422로 돌려준다."""

    def __init__(self, code: str, detail: str, *, missing: list[str] | None = None) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.missing = list(missing or [])


class ReferenceAudioError(Exception):
    """기준 음성 파일이 WAV가 아니거나 손상·빈 파일."""

    def __init__(self, code: str, detail: str, *, status_code: int = 422) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class ReferenceVoice:
    voice_id: str
    audio: bytes
    owner: str
    license: str
    purpose: str
    sha256: str
    created_at: str
    sample_rate: int
    duration_s: float
    size_bytes: int

    @property
    def source(self) -> str:
        return LICENSES.get(self.license.lower(), "licensed")

    def consent_record(self) -> dict[str, Any]:
        """백엔드 ``adapters.consent_record_ok`` 형식과 호환되는 동의 기록."""
        return {
            "consent": True,
            "source": self.source,
            "reference": f"{self.voice_id}.wav",
            "owner": self.owner,
            "license": self.license,
            "purpose": self.purpose,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "owner": self.owner,
            "license": self.license,
            "purpose": self.purpose,
            "consent_confirmed": True,
            "audio_sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "sample_rate": self.sample_rate,
            "duration_s": self.duration_s,
            "created_at": self.created_at,
        }


def validate_wav(data: bytes) -> tuple[int, float]:
    """WAV(PCM) 확인 → (sample_rate, duration_s). 아니면 ReferenceAudioError."""
    if not data:
        raise ReferenceAudioError("invalid_audio", "기준 음성 파일이 비어 있어요")
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ReferenceAudioError("invalid_audio", "WAV(RIFF/WAVE) 파일만 받아요")
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            channels = w.getnchannels()
            sampwidth = w.getsampwidth()
            rate = w.getframerate()
            frames = w.getnframes()
    except (wave.Error, EOFError) as e:
        raise ReferenceAudioError("invalid_audio", "WAV를 읽지 못했어요") from e
    if channels not in (1, 2) or sampwidth not in (1, 2, 3, 4) or not (8000 <= rate <= 48000):
        raise ReferenceAudioError("invalid_audio", "지원하지 않는 WAV 형식이에요")
    if frames <= 0 or rate <= 0:
        raise ReferenceAudioError("invalid_audio", "소리가 들어 있지 않아요")
    return rate, round(frames / float(rate), 2)


def _clean_text(value: Any, *, max_chars: int = MAX_FIELD_CHARS) -> str:
    if value is None:
        return ""
    return str(value).replace("\x00", " ").strip()[:max_chars]


class ReferenceVoiceStore:
    """``{root}/{voice_id}.wav`` + ``.meta.json`` + ``.wav.consent.json``."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser()

    def _validate_id(self, voice_id: str) -> str:
        clean = (voice_id or "").strip().lower()
        if not VOICE_ID_RE.match(clean):
            raise ReferenceAudioError(
                "invalid_voice_id",
                "voice_id는 영문 소문자·숫자·- _만, 1~64자여야 해요",
            )
        return clean

    def _paths(self, voice_id: str) -> tuple[Path, Path, Path]:
        base = self.root.resolve()
        audio_path = (base / f"{voice_id}.wav").resolve()
        meta_path = (base / f"{voice_id}.meta.json").resolve()
        sidecar_path = (base / f"{voice_id}.wav.consent.json").resolve()
        if audio_path.parent != base or meta_path.parent != base or sidecar_path.parent != base:
            raise ReferenceAudioError("invalid_voice_id", "저장 경로를 벗어날 수 없어요")
        return audio_path, meta_path, sidecar_path

    @staticmethod
    def _write_atomic(path: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def register(
        self,
        voice_id: str,
        audio: bytes,
        *,
        consent_confirmed: Any,
        owner: Any,
        license: Any,
        purpose: Any,
        max_bytes: int = 20 * 1024 * 1024,
    ) -> ReferenceVoice:
        """동의·권한 메타를 모두 확인한 뒤에만 저장한다. 하나라도 빠지면 ConsentError."""
        clean_id = self._validate_id(voice_id)
        owner_s = _clean_text(owner)
        license_s = _clean_text(license).lower()
        purpose_s = _clean_text(purpose)

        missing: list[str] = []
        if consent_confirmed is not True:
            missing.append("consent_confirmed")
        if not owner_s:
            missing.append("owner")
        if not license_s:
            missing.append("license")
        if not purpose_s:
            missing.append("purpose")
        if missing:
            raise ConsentError(
                "consent_required",
                "기준 음성은 동의·권한 메타(consent_confirmed, owner, license, purpose)가 "
                "모두 있어야 해요",
                missing=missing,
            )
        if license_s not in LICENSES:
            raise ConsentError(
                "invalid_license",
                "license는 self_recorded · licensed · written_consent · cc0 · "
                "public_domain 중 하나예요",
                missing=["license"],
            )
        if len(audio or b"") > max_bytes:
            raise ReferenceAudioError(
                "audio_too_large",
                f"기준 음성은 {max_bytes}바이트 이하여야 해요",
                status_code=413,
            )
        rate, duration_s = validate_wav(audio or b"")
        if duration_s < 0.5:
            raise ReferenceAudioError("audio_too_short", "기준 음성은 0.5초 이상이어야 해요")

        self.root.mkdir(parents=True, exist_ok=True)
        audio_path, meta_path, sidecar_path = self._paths(clean_id)
        created_at = datetime.now(UTC).isoformat(timespec="seconds")
        sha256 = hashlib.sha256(audio).hexdigest()
        source = LICENSES[license_s]
        meta = {
            "voice_id": clean_id,
            "consent_confirmed": True,
            "owner": owner_s,
            "license": license_s,
            "purpose": purpose_s,
            "source": source,
            "audio_file": audio_path.name,
            "audio_sha256": sha256,
            "size_bytes": len(audio),
            "sample_rate": rate,
            "duration_s": duration_s,
            "created_at": created_at,
        }
        sidecar = {
            "consent": True,
            "source": source,
            "reference": audio_path.name,
            "voice_id": clean_id,
            "owner": owner_s,
            "license": license_s,
            "purpose": purpose_s,
            "created_at": created_at,
        }
        self._write_atomic(audio_path, audio)
        self._write_atomic(
            meta_path, json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")
        )
        self._write_atomic(
            sidecar_path, json.dumps(sidecar, ensure_ascii=False, indent=2).encode("utf-8")
        )
        return ReferenceVoice(
            voice_id=clean_id,
            audio=audio,
            owner=owner_s,
            license=license_s,
            purpose=purpose_s,
            sha256=sha256,
            created_at=created_at,
            sample_rate=rate,
            duration_s=duration_s,
            size_bytes=len(audio),
        )

    def get(self, voice_id: str) -> ReferenceVoice | None:
        """동의 기록·sha256이 모두 맞는 기준 음성만 돌려준다. 아니면 None(변조·미등록)."""
        try:
            clean_id = self._validate_id(voice_id)
            audio_path, meta_path, _ = self._paths(clean_id)
        except ReferenceAudioError:
            return None
        if not audio_path.is_file() or not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            audio = audio_path.read_bytes()
        except (OSError, ValueError):
            return None
        if not isinstance(meta, dict) or meta.get("consent_confirmed") is not True:
            return None
        owner = _clean_text(meta.get("owner"))
        license_s = _clean_text(meta.get("license")).lower()
        purpose = _clean_text(meta.get("purpose"))
        if not owner or not purpose or license_s not in LICENSES:
            return None
        if meta.get("voice_id") != clean_id or meta.get("audio_file") != audio_path.name:
            return None
        if hashlib.sha256(audio).hexdigest() != meta.get("audio_sha256"):
            return None
        return ReferenceVoice(
            voice_id=clean_id,
            audio=audio,
            owner=owner,
            license=license_s,
            purpose=purpose,
            sha256=str(meta.get("audio_sha256")),
            created_at=str(meta.get("created_at") or ""),
            sample_rate=int(meta.get("sample_rate") or 0),
            duration_s=float(meta.get("duration_s") or 0.0),
            size_bytes=len(audio),
        )

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.root.is_dir():
            return out
        for meta_path in sorted(self.root.glob("*.meta.json")):
            voice_id = meta_path.name[: -len(".meta.json")]
            ref = self.get(voice_id)
            if ref is not None:
                out.append(ref.summary())
        return out

    def ids(self) -> list[str]:
        return [item["voice_id"] for item in self.list()]

    def first(self) -> ReferenceVoice | None:
        ids = self.ids()
        return self.get(ids[0]) if ids else None
