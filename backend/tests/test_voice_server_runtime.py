"""voice_server 실제 모델 통합(선택 실행) — Silero VAD 무음 게이트 + faster-whisper 실호출.

CI(백엔드 의존성만 있는 환경)에서는 faster_whisper·silero_vad가 없어 건너뛴다.
선택 설치 환경(예: ``backend/requirements-voice-local.txt``)에서
``VOICE_SERVER_TEST_WAV``(한국어 발화 wav)와
``VOICE_SERVER_TEST_CACHE_DIR``(faster-whisper 모델 캐시)를 주면 실제 모델로 돈다.

MeloTTS 합성·OpenVoice V2 실변환은 이 파일에서 부르지 않는다 — 2GB 샌드박스에서 OOM으로 프로세스가
죽기 때문(보고서 BLOCKED). 합성 경로는 ``test_voice_server_api.py``가 가짜 엔진으로 고정한다.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from voice_server.app import create_app
from voice_server.config import VoiceServerConfig
from voice_server.voices import ReferenceVoiceStore

from tests._voice_server_helpers import make_config, silence_wav


def _installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        import silero_vad  # noqa: F401
        import torch  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


RUNTIME = _installed()
SAMPLE_WAV = (
    Path(os.environ.get("VOICE_SERVER_TEST_WAV", ""))
    if os.environ.get("VOICE_SERVER_TEST_WAV")
    else None
)
CACHE_DIR = Path(
    os.environ.get("VOICE_SERVER_TEST_CACHE_DIR")
    or os.environ.get("VOICE_MODEL_CACHE")
    or (Path.home() / ".cache" / "ttedon-voice")
)


def _whisper_cached() -> bool:
    whisper_dir = CACHE_DIR / "whisper"
    return whisper_dir.is_dir() and any(whisper_dir.glob("models--*faster-whisper*"))


needs_runtime = pytest.mark.skipif(
    not (RUNTIME and SAMPLE_WAV and SAMPLE_WAV.is_file() and _whisper_cached()),
    reason=(
        "실제 음성 모델 환경이 아니다 (faster_whisper·silero_vad·torch 설치 + "
        "VOICE_SERVER_TEST_WAV + faster-whisper 캐시 필요)"
    ),
)


@needs_runtime
def test_real_silero_vad_skips_silence_then_whisper_transcribes_speech(tmp_path):
    cfg = VoiceServerConfig(
        token="runtime-token",
        cache_dir=str(CACHE_DIR),
        reference_dir=str(tmp_path / "refs"),
        preload_models="none",
        stt_model="small",
        device="cpu",
    )
    app = create_app(
        cfg,
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        mutate_env=False,
        run_preload=False,
    )
    headers = {"Authorization": "Bearer runtime-token"}
    with TestClient(app) as c:
        ready = c.get("/health/ready").json()
        assert ready["engines"]["vad"]["silero_installed"] is True
        assert ready["engines"]["stt"]["installed"] is True
        assert ready["engines"]["stt"]["loaded"] is False

        # 1) 무음 → Silero VAD가 막고 faster-whisper는 부르지 않는다
        silent = c.post(
            "/v1/transcribe",
            files={"file": ("silence.wav", silence_wav(2.0), "audio/wav")},
            headers=headers,
        )
        assert silent.status_code == 200, silent.text
        sbody = silent.json()
        assert sbody["skipped_stt"] is True and sbody["transcript"] == ""
        assert sbody["vad"]["backend"] == "silero_vad" and sbody["vad"]["speech"] is False
        assert c.get("/health/ready").json()["engines"]["stt"]["loaded"] is False

        # 2) 실제 한국어 발화 → VAD 통과 + faster-whisper 전사
        speech = c.post(
            "/v1/transcribe",
            files={"file": ("speech.wav", SAMPLE_WAV.read_bytes(), "audio/wav")},
            data={"language": "ko"},
            headers=headers,
        )
        assert speech.status_code == 200, speech.text
        body = speech.json()
        assert body["skipped_stt"] is False and body["transcript"].strip() != ""
        assert body["vad"]["backend"] == "silero_vad" and body["vad"]["speech"] is True
        assert body["model"] == "small" and body["provider"] == "voice_server"
        after = c.get("/health/ready").json()
        assert after["engines"]["stt"]["loaded"] is True
        assert after["engines"]["stt"]["load_ms"] is not None
        assert after["memory"]["rss_mb"] > 0


@needs_runtime
def test_real_engines_report_openvoice_status_honestly(tmp_path):
    """이 환경에서 OpenVoice V2·MeloTTS가 실제로 쓸 수 있는지 /health/ready가 사실대로 말한다."""
    app = create_app(
        make_config(tmp_path),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        mutate_env=False,
        run_preload=False,
    )
    with TestClient(app) as c:
        ready = c.get("/health/ready").json()
        ov = ready["engines"]["openvoice"]
        tts = ready["engines"]["tts"]
        # OpenVoice는 체크포인트·패키지가 없으면 installed False + 이유를 남긴다
        if not ov["installed"]:
            assert ov["missing_reason"] in (
                "openvoice_not_installed",
                "torch_not_installed",
                "openvoice_config_missing",
                "openvoice_checkpoint_missing",
                "openvoice_source_se_missing",
            )
        # MeloTTS는 패키지가 있을 때만 installed True(모델 로드는 PRELOAD에서만)
        if tts["installed"]:
            assert tts["loaded"] is False
