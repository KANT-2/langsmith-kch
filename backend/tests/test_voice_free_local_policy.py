"""무료 로컬 안전 정책: VOICE_PROVIDER=local은 유료 OpenAI 음성 API를 절대 자동 호출하지 않는다."""

from __future__ import annotations

import urllib.request

import pytest

from app.config import Settings, get_settings
from app.main import app
from app.voice import provider as vp
from app.voice.local_provider import LocalVoiceProvider
from app.voice.provider import OpenAIVoiceProvider, VoiceProviderError, make_voice_provider


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **{"openai_api_key": "sk-test-key", **kw})


def test_local_with_openai_key_still_selects_local_only(monkeypatch):
    # OpenAI 생성자가 불리면 실패한다 — local 모드가 유료 provider를 만들지 않음을 강제
    def _boom(*a, **k):
        raise AssertionError("VOICE_PROVIDER=local must not construct OpenAIVoiceProvider")

    monkeypatch.setattr(vp, "OpenAIVoiceProvider", _boom)
    p = make_voice_provider(_settings(voice_provider="local"))
    assert isinstance(p, LocalVoiceProvider) and p.name == "local"
    assert not isinstance(p, OpenAIVoiceProvider)


def test_local_transcribe_and_synthesize_never_touch_network(monkeypatch):
    calls: list[str] = []

    def _no_network(req, timeout=None):
        calls.append(getattr(req, "full_url", str(req)))
        raise AssertionError("local provider called urllib (paid OpenAI audio API)")

    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    from app.voice import adapters as ad

    monkeypatch.setattr(ad.FasterWhisperAdapter, "is_installed", classmethod(lambda cls: False))
    monkeypatch.setattr(ad.MeloTTSAdapter, "is_installed", classmethod(lambda cls: False))
    p = make_voice_provider(_settings(voice_provider="local"))
    with pytest.raises(VoiceProviderError):
        p.transcribe(b"RIFF....", "audio/wav", "a.wav")
    with pytest.raises(VoiceProviderError):
        p.synthesize("안녕하세요")
    assert calls == []


def test_local_missing_packages_is_503_not_openai_fallback(client, monkeypatch):
    from app.voice import adapters as ad
    from app.voice import audio

    monkeypatch.setattr(ad.FasterWhisperAdapter, "is_installed", classmethod(lambda cls: False))
    monkeypatch.setattr(ad.MeloTTSAdapter, "is_installed", classmethod(lambda cls: False))
    prev_provider, prev = app.state.voice_provider, get_settings()
    app.state.voice_provider = make_voice_provider(_settings(voice_provider="local"))
    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-test-key", raising=False)
    monkeypatch.setattr(get_settings(), "voice_provider", "local", raising=False)
    try:
        r = client.post(
            "/api/voice/transcribe",
            files={"file": ("voice.wav", audio.stub_payload("안녕"), "audio/wav")},
        )
        assert r.status_code == 503 and r.json()["error"] == "voice_local_unavailable"
        assert prev.voice_provider in ("auto", "local", "openai", "stub")
    finally:
        app.state.voice_provider = prev_provider


def test_auto_prefers_local_with_key_even_for_transcribe(client, monkeypatch):
    """auto + OpenAI 키 + 로컬 패키지 설치 → 전사 요청은 로컬(무료)만 부른다."""
    from app.voice import audio
    from app.voice.local_provider import LocalVoiceProvider

    called: list[str] = []
    prev = app.state.voice_provider
    p = LocalVoiceProvider()
    monkeypatch.setattr(
        p,
        "available",
        lambda: {"stt": True, "tts": True},
    )

    def _transcribe(data, content_type, filename, **kw):
        called.append("local")
        from app.voice.provider import TranscriptionResult

        return TranscriptionResult(
            transcript="로컬 전사", duration_s=0.5, provider="local", language="ko"
        )

    monkeypatch.setattr(p, "transcribe", _transcribe)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("paid OpenAI audio call in local mode")
        ),
    )
    app.state.voice_provider = p
    try:
        r = client.post(
            "/api/voice/transcribe",
            files={"file": ("voice.wav", audio.stub_payload("로컬"), "audio/wav")},
        )
        assert r.status_code == 200, r.text
        assert r.json()["provider"] == "local" and r.json()["transcript"] == "로컬 전사"
        assert called == ["local"]
    finally:
        app.state.voice_provider = prev
