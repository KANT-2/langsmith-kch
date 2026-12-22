"""OpenVoice V2 톤 색 변환 (``ToneColorConverter``) — MeloTTS 합성음에 캐릭터 음색 입히기.

- 라이선스: 코드 MIT / MyShell. **목소리 자체의 권한은 별도** — ``ReferenceVoiceStore``에
  동의·권한 메타가 있고 sha256이 맞는 기준 음성만 받는다.
- 체크포인트: ``checkpoints_v2/converter/{config.json, checkpoint.pth}``(약 131MB) +
  기준 화자 임베딩 ``ses``(``checkpoints_v2/base_speakers/ses/kr.pth`` ≈ 1.7KB, V2는 MeloTTS가
  기준 화자다). ``VoiceServerConfig.resolved_openvoice_checkpoints()``가 converter 폴더를 가리킨다.
- ``convert``의 ``tau``(기본 0.3)는 톤 색을 얼마나 강하게 옮길지다. 크면 기준 음색에 가까워진다.
- 패키지·체크포인트가 없거나 로드·변환이 실패하면 ``EngineError`` — 호출자(파이프라인)가
  MeloTTS 원본으로 자동 폴백한다.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import sys
import tempfile
import threading
import time
from typing import Any

from ..errors import FALLBACK_TTS, EngineError

DEFAULT_TAU = 0.3
WATERMARK_MESSAGE = "@ttedon"  # OpenVoice가 넣는 들리지 않는 생성음 워터마크
MIN_RAM_MB = 3000  # OpenVoice V2 CPU 피크(약 2.78GB, 공개 벤치) + MeloTTS 합성 여유


def _installed(module_name: str) -> bool:
    if module_name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


class OpenVoiceEngine:
    name = "openvoice-v2"

    def __init__(
        self,
        *,
        checkpoints_dir: str | pathlib.Path,
        device: str = "cpu",
        source_se_path: str | pathlib.Path | None = None,
    ) -> None:
        self.checkpoints_dir = pathlib.Path(checkpoints_dir).expanduser()
        self.device = device
        self.source_se_path = pathlib.Path(source_se_path).expanduser() if source_se_path else None
        self._converter = None
        self._source_se = None
        self._lock = threading.Lock()
        self.load_ms: float | None = None
        self.loaded_at: float | None = None
        self.last_error: str | None = None
        self.last_stats: dict[str, Any] = {}

    @property
    def config_path(self) -> pathlib.Path:
        return self.checkpoints_dir / "config.json"

    @property
    def checkpoint_path(self) -> pathlib.Path:
        return self.checkpoints_dir / "checkpoint.pth"

    def resolve_source_se(self) -> pathlib.Path | None:
        """기준(MeloTTS KR) 화자 임베딩 경로. V2 배치와 예전 배치를 모두 찾는다."""
        candidates: list[pathlib.Path] = []
        if self.source_se_path:
            candidates.append(self.source_se_path)
        env = (os.environ.get("VOICE_OPENVOICE_SOURCE_SE") or "").strip()
        if env:
            candidates.append(pathlib.Path(env).expanduser())
        base = self.checkpoints_dir
        candidates += [
            base / "ses" / "ko.pth",
            base / "ses" / "kr.pth",
            base.parent / "ses" / "ko.pth",
            base.parent / "base_speakers" / "ses" / "kr.pth",
            base.parent / "base_speakers" / "ses" / "ko.pth",
        ]
        for path in candidates:
            if path.is_file():
                return path
        return None

    def installed(self) -> bool:
        """패키지·체크포인트·기준 화자 임베딩이 모두 있어야 True."""
        return bool(
            _installed("openvoice")
            and _installed("torch")
            and self.config_path.is_file()
            and self.checkpoint_path.is_file()
            and self.resolve_source_se() is not None
        )

    @property
    def loaded(self) -> bool:
        return self._converter is not None

    def _missing_reason(self) -> str | None:
        if not _installed("openvoice"):
            return "openvoice_not_installed"
        if not _installed("torch"):
            return "torch_not_installed"
        if not self.config_path.is_file():
            return "openvoice_config_missing"
        if not self.checkpoint_path.is_file():
            return "openvoice_checkpoint_missing"
        if self.resolve_source_se() is None:
            return "openvoice_source_se_missing"
        return None

    def load(self) -> None:
        if self._converter is not None:
            return
        reason = self._missing_reason()
        if reason is not None:
            raise EngineError(
                "voice_conversion_unavailable",
                f"OpenVoice V2를 쓸 수 없어요 ({reason})",
                status_code=503,
                stage="voice_conversion",
                engine=self.name,
                fallback_chain=FALLBACK_TTS,
                extra={"reason": reason, "checkpoints_dir": str(self.checkpoints_dir)},
            )
        with self._lock:
            if self._converter is not None:
                return
            started = time.perf_counter()
            try:
                import torch
                from openvoice.api import ToneColorConverter

                converter = ToneColorConverter(str(self.config_path), device=self.device)
                converter.load_ckpt(str(self.checkpoint_path))
                src_se_path = self.resolve_source_se()
                assert src_se_path is not None  # _missing_reason에서 확인
                device = "cpu" if str(self.device) == "cpu" else self.device
                self._source_se = torch.load(str(src_se_path), map_location=device)
            except Exception as e:  # noqa: BLE001 — 체크포인트 손상·버전 오류
                self.last_error = f"{type(e).__name__}: {str(e)[:200]}"
                raise EngineError(
                    "voice_conversion_load_failed",
                    f"OpenVoice V2를 불러오지 못했어요 ({type(e).__name__})",
                    status_code=503,
                    stage="voice_conversion",
                    engine=self.name,
                    fallback_chain=FALLBACK_TTS,
                    extra={"error": self.last_error},
                ) from e
            self._converter = converter
            self.load_ms = round((time.perf_counter() - started) * 1000.0, 1)
            self.loaded_at = time.time()

    def convert(
        self, source_audio: bytes, reference_audio: bytes, *, tau: float = DEFAULT_TAU
    ) -> bytes:
        """MeloTTS 합성 wav + 기준 음성 wav → 캐릭터 음색 wav. 실패는 EngineError."""
        self.load()
        if not source_audio:
            raise EngineError(
                "voice_conversion_failed",
                "변환할 음성이 비어 있어요",
                status_code=422,
                stage="voice_conversion",
                engine=self.name,
                fallback_chain=FALLBACK_TTS,
            )
        if not reference_audio:
            raise EngineError(
                "voice_conversion_failed",
                "기준 음성이 비어 있어요",
                status_code=422,
                stage="voice_conversion",
                engine=self.name,
                fallback_chain=FALLBACK_TTS,
            )
        fd_src, src_path = tempfile.mkstemp(suffix=".wav")
        fd_ref, ref_path = tempfile.mkstemp(suffix=".wav")
        fd_out, out_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd_src)
        os.close(fd_ref)
        os.close(fd_out)
        started = time.perf_counter()
        try:
            pathlib.Path(src_path).write_bytes(source_audio)
            pathlib.Path(ref_path).write_bytes(reference_audio)
            try:
                from openvoice import se_extractor

                target_se, _ = se_extractor.get_se(ref_path, self._converter, vad=True)
                kwargs: dict[str, Any] = {
                    "audio_src_path": src_path,
                    "src_se": self._source_se,
                    "tgt_se": target_se,
                    "output_path": out_path,
                    "message": WATERMARK_MESSAGE,
                }
                if abs(float(tau) - DEFAULT_TAU) > 1e-9:
                    kwargs["tau"] = float(tau)
                self._converter.convert(**kwargs)
                data = pathlib.Path(out_path).read_bytes()
            except Exception as e:  # noqa: BLE001 — 변환 실패는 모두 EngineError
                message = str(e)[:200]
                oom = isinstance(e, MemoryError) or "memory allocation" in message.lower()
                self.last_error = f"{type(e).__name__}: {message}"
                raise EngineError(
                    "voice_conversion_failed",
                    f"음색 변환에 실패했어요 ({type(e).__name__})",
                    status_code=507 if oom else 500,
                    stage="voice_conversion",
                    engine=self.name,
                    oom_hint=oom,
                    fallback_chain=FALLBACK_TTS,
                    extra={"error": self.last_error},
                ) from e
            if not data:
                raise EngineError(
                    "voice_conversion_failed",
                    "변환된 오디오가 비어 있어요",
                    status_code=502,
                    stage="voice_conversion",
                    engine=self.name,
                    fallback_chain=FALLBACK_TTS,
                )
            self.last_stats = {
                "convert_ms": round((time.perf_counter() - started) * 1000.0, 1),
                "tau": round(float(tau), 3),
                "size_bytes": len(data),
            }
            return data
        finally:
            for path in (src_path, ref_path, out_path):
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def status(self) -> dict[str, Any]:
        missing = self._missing_reason()
        return {
            "name": self.name,
            "installed": self.installed(),
            "loaded": self.loaded,
            "checkpoints_dir": str(self.checkpoints_dir),
            "config_present": self.config_path.is_file(),
            "checkpoint_present": self.checkpoint_path.is_file(),
            "source_se": str(self.resolve_source_se()) if self.resolve_source_se() else None,
            "device": self.device,
            "missing_reason": missing,
            "load_ms": self.load_ms,
            "loaded_at": self.loaded_at,
            "last_error": self.last_error,
            "last_stats": dict(self.last_stats),
            "min_ram_mb": MIN_RAM_MB,
        }
