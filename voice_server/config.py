"""voice_server 환경 설정. 모든 값은 환경변수로만 받는다(서버 간 비밀은 URL/본문에 넣지 않는다).

표 전체는 ``voice_server/README.md``에 있다. 핵심만:
- ``VOICE_SERVER_TOKEN``: ``/v1/*`` Bearer 토큰. 비우면 개발용으로 인증을 끈다(``auth_enabled``).
- ``VOICE_SERVER_PORT``/``PORT``: 기본 7860(HF Spaces Docker).
- ``VOICE_SERVER_DEVICE``: auto(cuda 있으면 cuda:0) · cpu · cuda:0.
- ``VOICE_SERVER_CACHE_DIR``: 캐시 뿌리. 하위에 HF_HOME·MELO_CACHE_DIR·OPENVOICE_CACHE_DIR·whisper.
- ``VOICE_OPENVOICE_CHECKPOINTS``: ToneColorConverter 폴더(기본 ``checkpoints_v2/converter``).
- ``VOICE_REFERENCE_DIR``: 동의된 기준 음성 저장 폴더.
- ``PRELOAD_MODELS``: all · stt · tts · openvoice · none. 로딩 동안 503 ``warming_up``.
- ``OPENVOICE_ENABLED``: auto · true · false.
- ``VOICE_PROFILE_DEFAULT``: calm · warm · urgent · thinking.
- ``VOICE_SERVER_MAX_CONCURRENCY``/``MAX_QUEUE``/``QUEUE_TIMEOUT_S``/``REQUEST_TIMEOUT_S``/
  ``OPENVOICE_TIMEOUT_S``: 동시성·대기열·제한 시간.
- ``VOICE_SERVER_VAD_ENABLED``/``VAD_THRESHOLD``/``MAX_AUDIO_BYTES``/``MAX_TEXT_CHARS``/
  ``REFERENCE_MAX_BYTES``: 입력 한도.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PRELOAD_CHOICES = ("all", "stt", "tts", "openvoice", "none")
OPENVOICE_MODE_CHOICES = ("auto", "true", "false")


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name, "").lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = _env(name, "")
    if not raw:
        return default
    try:
        return max(minimum, int(float(raw)))
    except ValueError:
        return default


def _env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = _env(name, "")
    if not raw:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def normalize_preload(value: str | None) -> tuple[str, ...]:
    """PRELOAD_MODELS 값 → 로딩할 대상 목록. 기본 all."""
    raw = (value or "all").strip().lower()
    if raw in ("all", "true", "1", "yes", "on"):
        return ("stt", "tts", "openvoice")
    if raw in ("none", "false", "0", "no", "off", ""):
        return ()
    out: list[str] = []
    for part in raw.replace(";", ",").split(","):
        key = part.strip()
        if key in ("all",):
            return ("stt", "tts", "openvoice")
        if key in ("stt", "whisper", "faster-whisper") and "stt" not in out:
            out.append("stt")
        if key in ("tts", "melo", "melotts") and "tts" not in out:
            out.append("tts")
        if key in ("openvoice", "openvoice-v2") and "openvoice" not in out:
            out.append("openvoice")
    return tuple(out)


def normalize_openvoice_mode(value: str | None) -> str:
    raw = (value or "auto").strip().lower()
    if raw in ("true", "1", "on", "yes"):
        return "true"
    if raw in ("false", "0", "off", "no"):
        return "false"
    return "auto"


@dataclass(frozen=True)
class VoiceServerConfig:
    token: str = ""
    host: str = "0.0.0.0"
    port: int = 7860
    device: str = "auto"  # auto | cpu | cuda | cuda:0
    stt_model: str = "small"
    stt_compute_type: str = ""  # 비우면 device로 자동(cpu=int8, cuda=float16)
    stt_language: str = "ko"
    stt_beam_size: int = 1

    cache_dir: str = ""
    hf_home: str = ""
    melo_cache_dir: str = ""
    openvoice_cache_dir: str = ""
    openvoice_checkpoints: str = ""
    reference_dir: str = ""

    preload_models: str = "all"
    openvoice_enabled: str = "auto"
    profile_default: str = "calm"

    # VAD
    vad_enabled: bool = True
    vad_threshold: float = 0.5
    vad_min_speech_ms: int = 120

    # 운영 안정 장치
    max_concurrency: int = 1
    max_queue: int = 8
    queue_timeout_s: float = 10.0
    request_timeout_s: float = 120.0
    openvoice_timeout_s: float = 30.0

    # 입력 한도
    max_audio_bytes: int = 10 * 1024 * 1024
    reference_max_bytes: int = 20 * 1024 * 1024
    max_text_chars: int = 1000
    stream_max_chunks: int = 12
    stream_chunk_chars: int = 140

    # 테스트·문서용: uvicorn 로그 레벨
    log_level: str = "INFO"

    def resolved_cache_dir(self) -> Path:
        base = (
            self.cache_dir
            or _env("VOICE_MODEL_CACHE")
            or str(Path.home() / ".cache" / "ttedon-voice")
        )
        return Path(base).expanduser()

    def resolved_hf_home(self) -> Path:
        return (
            Path(self.hf_home).expanduser()
            if self.hf_home
            else self.resolved_cache_dir() / "huggingface"
        )

    def resolved_melo_cache_dir(self) -> Path:
        if self.melo_cache_dir:
            return Path(self.melo_cache_dir).expanduser()
        return self.resolved_cache_dir() / "melo"

    def resolved_openvoice_cache_dir(self) -> Path:
        if self.openvoice_cache_dir:
            return Path(self.openvoice_cache_dir).expanduser()
        return self.resolved_cache_dir() / "openvoice"

    def resolved_openvoice_checkpoints(self) -> Path:
        if self.openvoice_checkpoints:
            return Path(self.openvoice_checkpoints).expanduser()
        return self.resolved_openvoice_cache_dir() / "checkpoints_v2" / "converter"

    def resolved_reference_dir(self) -> Path:
        if self.reference_dir:
            return Path(self.reference_dir).expanduser()
        return self.resolved_cache_dir() / "voice_references"

    def resolved_preload(self) -> tuple[str, ...]:
        return normalize_preload(self.preload_models)

    def resolved_openvoice_mode(self) -> str:
        return normalize_openvoice_mode(self.openvoice_enabled)

    def resolved_device(self) -> str:
        """auto면 torch가 CUDA를 쓸 수 있을 때만 cuda:0, 없으면 cpu."""
        raw = (self.device or "auto").strip().lower()
        if raw in ("auto", ""):
            return "cuda:0" if _cuda_available() else "cpu"
        if raw == "cuda":
            return "cuda:0"
        return raw

    def resolved_compute_type(self) -> str:
        if self.stt_compute_type:
            return self.stt_compute_type
        return "float16" if self.resolved_device().startswith("cuda") else "int8"

    def apply_cache_env(self) -> dict[str, str]:
        """HF_HOME 등 캐시 환경변수를 프로세스에 반영하고 값을 돌려준다 (SDK가 직접 읽는다)."""
        values = {
            "HF_HOME": str(self.resolved_hf_home()),
            "MELO_CACHE_DIR": str(self.resolved_melo_cache_dir()),
            "OPENVOICE_CACHE_DIR": str(self.resolved_openvoice_cache_dir()),
        }
        for key, value in values.items():
            os.environ[key] = value
        return values

    def cache_summary(self) -> dict:
        hf = self.resolved_hf_home()
        melo = self.resolved_melo_cache_dir()
        ov = self.resolved_openvoice_checkpoints()
        return {
            "cache_dir": str(self.resolved_cache_dir()),
            "hf_home": str(hf),
            "melo_cache_dir": str(melo),
            "openvoice_cache_dir": str(self.resolved_openvoice_cache_dir()),
            "openvoice_checkpoints": str(ov),
            "reference_dir": str(self.resolved_reference_dir()),
            "exists": {
                "hf_home": hf.is_dir(),
                "melo_cache_dir": melo.is_dir(),
                "openvoice_checkpoints": ov.is_dir(),
                "reference_dir": self.resolved_reference_dir().is_dir(),
            },
        }

    @classmethod
    def from_env(cls) -> VoiceServerConfig:
        port_raw = _env("VOICE_SERVER_PORT") or _env("PORT")
        port = int(port_raw) if port_raw.isdigit() else 7860
        return cls(
            token=_env("VOICE_SERVER_TOKEN"),
            host=_env("VOICE_SERVER_HOST", "0.0.0.0"),
            port=port,
            device=_env("VOICE_SERVER_DEVICE", "auto"),
            stt_model=_env("VOICE_SERVER_STT_MODEL", "small"),
            stt_compute_type=_env("VOICE_SERVER_STT_COMPUTE_TYPE"),
            stt_language=_env("VOICE_SERVER_STT_LANGUAGE", "ko"),
            stt_beam_size=_env_int("VOICE_SERVER_STT_BEAM_SIZE", 1, minimum=1),
            cache_dir=_env("VOICE_SERVER_CACHE_DIR"),
            hf_home=_env("HF_HOME"),
            melo_cache_dir=_env("MELO_CACHE_DIR"),
            openvoice_cache_dir=_env("OPENVOICE_CACHE_DIR"),
            openvoice_checkpoints=_env("VOICE_OPENVOICE_CHECKPOINTS"),
            reference_dir=_env("VOICE_REFERENCE_DIR"),
            preload_models=_env("PRELOAD_MODELS", "all"),
            openvoice_enabled=_env("OPENVOICE_ENABLED", "auto"),
            profile_default=_env("VOICE_PROFILE_DEFAULT", "calm"),
            vad_enabled=_env_bool("VOICE_SERVER_VAD_ENABLED", True),
            vad_threshold=_env_float("VOICE_SERVER_VAD_THRESHOLD", 0.5, minimum=0.0),
            vad_min_speech_ms=_env_int("VOICE_SERVER_VAD_MIN_SPEECH_MS", 120, minimum=0),
            max_concurrency=_env_int("VOICE_SERVER_MAX_CONCURRENCY", 1, minimum=1),
            max_queue=_env_int("VOICE_SERVER_MAX_QUEUE", 8, minimum=0),
            queue_timeout_s=_env_float("VOICE_SERVER_QUEUE_TIMEOUT_S", 10.0, minimum=0.0),
            request_timeout_s=_env_float("VOICE_SERVER_REQUEST_TIMEOUT_S", 120.0, minimum=0.1),
            openvoice_timeout_s=_env_float("VOICE_SERVER_OPENVOICE_TIMEOUT_S", 30.0, minimum=0.05),
            max_audio_bytes=_env_int("VOICE_SERVER_MAX_AUDIO_BYTES", 10 * 1024 * 1024, minimum=1),
            reference_max_bytes=_env_int(
                "VOICE_SERVER_REFERENCE_MAX_BYTES", 20 * 1024 * 1024, minimum=1
            ),
            max_text_chars=_env_int("VOICE_SERVER_MAX_TEXT_CHARS", 1000, minimum=1),
            stream_max_chunks=_env_int("VOICE_SERVER_STREAM_MAX_CHUNKS", 12, minimum=1),
            stream_chunk_chars=_env_int("VOICE_SERVER_STREAM_CHUNK_CHARS", 140, minimum=10),
            log_level=_env("VOICE_SERVER_LOG_LEVEL", "INFO").upper(),
        )


def _cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001 — torch 미설치·드라이버 오류는 CPU로 본다
        return False
