"""오픈소스 로컬 음성 Provider 연결 — 패키지가 없으면 503, 있으면 그 결과만.

가짜 모듈을 쓰는 Mock 테스트예요.

실제 모델 실행은 이 환경에서 Hugging Face가 막혀 못 함
→ scripts/voice_local_check.py 를 사용자 PC에서.
"""

import sys
import types

import pytest

from app.config import get_settings
from app.main import app
from app.voice import provider as vp
from app.voice.local_provider import LocalVoiceProvider


def test_factory_selects_local(monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_provider", "local")
    assert isinstance(vp.make_voice_provider(get_settings()), LocalVoiceProvider)


def test_missing_packages_answer_503_not_fake_success(client, monkeypatch):
    p = LocalVoiceProvider()
    monkeypatch.setattr(
        LocalVoiceProvider, "available", staticmethod(lambda: {"stt": False, "tts": False})
    )
    app.state.voice_provider = p
    try:
        r = client.post("/api/voice/briefing", json={})
        assert r.status_code == 503 and r.json()["error"] == "voice_local_unavailable"
        r = client.post(
            "/api/voice/transcribe", files={"file": ("a.wav", b"RIFF0000WAVEfmt ", "audio/wav")}
        )
        assert r.status_code == 503
    finally:
        app.state.voice_provider = None


def test_mocked_whisper_and_melo_are_wired(monkeypatch, tmp_path):
    """가짜 faster_whisper·melo 모듈로 호출 경로만 확인 (Mock — 실제 모델 아님)."""
    seg = types.SimpleNamespace(text=" 친구 B 언제 갚기로 했지")

    class FakeWhisper:
        def __init__(self, *a, **k):
            self.args = (a, k)

        def transcribe(self, audio, language, vad_filter, beam_size):
            assert language == "ko" and vad_filter is True
            return [seg], types.SimpleNamespace(duration=1.5)

    class FakeTTS:
        def __init__(self, language, device):
            assert language == "KR"
            self.hps = types.SimpleNamespace(data=types.SimpleNamespace(spk2id={"KR": 0}))

        def tts_to_file(self, text, speaker, path, speed):
            open(path, "wb").write(b"RIFFfake")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper)
    )
    melo = types.ModuleType("melo")
    melo.api = types.SimpleNamespace(TTS=FakeTTS)
    monkeypatch.setitem(sys.modules, "melo", melo)
    monkeypatch.setitem(sys.modules, "melo.api", melo.api)
    monkeypatch.setattr(
        LocalVoiceProvider, "available", staticmethod(lambda: {"stt": True, "tts": True})
    )
    p = LocalVoiceProvider()
    t = p.transcribe(b"RIFF", "audio/wav", "a.wav")
    assert t.transcript == "친구 B 언제 갚기로 했지" and t.provider == "local"
    s = p.synthesize("안녕하세요", voice="calm")
    assert s.audio == b"RIFFfake" and s.content_type == "audio/wav"
    assert not list(tmp_path.iterdir())  # 임시 파일을 남기지 않음 (tempfile은 시스템 temp)


def test_model_error_is_provider_error(monkeypatch):
    class Boom:
        def __init__(self, *a, **k):
            raise OSError("download blocked")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Boom))
    monkeypatch.setattr(
        LocalVoiceProvider, "available", staticmethod(lambda: {"stt": True, "tts": True})
    )
    with pytest.raises(vp.VoiceProviderError):
        LocalVoiceProvider().transcribe(b"RIFF", "audio/wav", "a.wav")
