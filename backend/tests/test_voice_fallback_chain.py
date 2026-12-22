"""폴백 체인 검증: OpenVoice V2 실패 → MeloTTS → 브라우저 TTS → 텍스트 · 유료 음성 API 호출 0건.

1. LocalVoiceProvider: MeloTTS 합성 출력 → OpenVoiceAdapter.convert(tau=프리셋) 배선과
   기준 음성 미등록·동의 미완료·변환 실패 시 MeloTTS 원본 자동 복구.
2. 백엔드 API + FallbackChainProvider: remote(죽음) → local(MeloTTS 대역) → stub
   (화면이 브라우저 TTS → 글).
3. 모든 경로에서 api.openai.com(유료) 호출은 0건.
"""

from __future__ import annotations

import json
import sys
import types
import urllib.error

import pytest

from app.main import app
from app.voice import provider as vp
from app.voice.local_provider import LocalVoiceProvider
from app.voice.preferences import STYLES
from app.voice.provider import (
    SpeechResult,
    StubVoiceProvider,
    VoiceProviderError,
    make_voice_provider,
)
from app.voice.remote_provider import FallbackChainProvider, RemoteVoiceProvider
from tests._voice_server_helpers import speech_wav

MELO_AUDIO = b"RIFFmelo-original-wav"
CONVERTED_AUDIO = b"RIFFopenvoice-converted-wav"


def _install_fake_melo(monkeypatch):
    speeds: list[float] = []

    class FakeTTS:
        def __init__(self, language, device):
            assert language == "KR"
            self.hps = types.SimpleNamespace(data=types.SimpleNamespace(spk2id={"KR": 0}))

        def tts_to_file(self, text, speaker, path, speed):
            speeds.append(speed)
            with open(path, "wb") as fh:
                fh.write(MELO_AUDIO)

    melo = types.ModuleType("melo")
    melo.api = types.SimpleNamespace(TTS=FakeTTS)
    monkeypatch.setitem(sys.modules, "melo", melo)
    monkeypatch.setitem(sys.modules, "melo.api", melo.api)
    from app.voice import adapters as ad

    monkeypatch.setattr(ad.MeloTTSAdapter, "is_installed", classmethod(lambda cls: True))
    return speeds


class FakeOpenVoiceAdapter:
    def __init__(
        self,
        *,
        converted: bytes = CONVERTED_AUDIO,
        error: Exception | None = None,
        installed: bool = True,
    ) -> None:
        self.converted = converted
        self.error = error
        self._installed = installed
        self.calls: list[dict] = []

    def is_installed(self) -> bool:
        return self._installed

    def convert(
        self, source_audio, *, reference_voice=None, consent_record=None, out_format="wav", tau=0.3
    ) -> bytes:
        self.calls.append(
            {
                "src": source_audio,
                "ref": reference_voice,
                "consent": consent_record,
                "tau": tau,
            }
        )
        if self.error is not None:
            raise self.error
        return self.converted


def _reference_env(monkeypatch, tmp_path, *, sidecar: dict | None | bool = True):
    ref = tmp_path / "character.wav"
    ref.write_bytes(speech_wav(1.0))
    ckpt = tmp_path / "checkpoints_v2" / "converter"
    ckpt.mkdir(parents=True)
    monkeypatch.setenv("VOICE_OPENVOICE_REFERENCE", str(ref))
    monkeypatch.setenv("VOICE_OPENVOICE_CHECKPOINTS", str(ckpt))
    if sidecar is True:
        sidecar = {"consent": True, "source": "self_recorded", "reference": ref.name}
    if sidecar is not None and sidecar is not False:
        (tmp_path / "character.wav.consent.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return ref, ckpt


def test_local_provider_wires_melotts_audio_through_openvoice_with_preset_tau(
    monkeypatch, tmp_path
):
    speeds = _install_fake_melo(monkeypatch)
    ref, _ = _reference_env(monkeypatch, tmp_path)
    adapter = FakeOpenVoiceAdapter()
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="auto")
    res = p.synthesize("안녕하세요, 떼돈이에요.", voice="warm")
    assert res.provider == "local" and res.audio == CONVERTED_AUDIO and res.warning is None
    assert speeds == [0.95]  # warm 프리셋 속도
    call = adapter.calls[0]
    assert call["src"] == MELO_AUDIO  # MeloTTS 합성 출력이 그대로 들어간다
    assert call["ref"] == ref.read_bytes()
    assert call["consent"]["consent"] is True and call["consent"]["source"] == "self_recorded"
    assert call["tau"] == pytest.approx(0.35)  # warm 프리셋 tau
    assert p.last_openvoice["applied"] is True and p.last_openvoice["profile"] == "warm"


def test_local_provider_converts_on_reassuring_emotion_alias_and_urgent(monkeypatch, tmp_path):
    speeds = _install_fake_melo(monkeypatch)
    _reference_env(monkeypatch, tmp_path)
    adapter = FakeOpenVoiceAdapter()
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="auto")
    p.synthesize("긴급 안내", voice="alert")
    p.synthesize("차분한 안내", instructions=STYLES["calm"])
    assert speeds == [1.08, 0.97]
    assert [round(c["tau"], 2) for c in adapter.calls] == [0.25, 0.30]


def test_openvoice_failure_falls_back_to_melotts_original(monkeypatch, tmp_path):
    _install_fake_melo(monkeypatch)
    _reference_env(monkeypatch, tmp_path)
    adapter = FakeOpenVoiceAdapter(error=VoiceProviderError("tts_failed", "MemoryError"))
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="true")
    res = p.synthesize("안녕하세요", voice="calm")
    assert res.provider == "local" and res.audio == MELO_AUDIO  # MeloTTS 원본 그대로
    assert res.warning == "openvoice_fallback:melotts (conversion_failed:tts_failed)"
    assert len(adapter.calls) == 1
    assert p.last_openvoice["applied"] is False


def test_openvoice_disabled_or_unconnected_skips_without_warning(monkeypatch, tmp_path):
    _install_fake_melo(monkeypatch)
    _reference_env(monkeypatch, tmp_path)

    adapter = FakeOpenVoiceAdapter()
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="false")
    res = p.synthesize("안녕하세요", voice="calm")
    assert res.audio == MELO_AUDIO and res.warning is None and adapter.calls == []

    monkeypatch.delenv("VOICE_OPENVOICE_REFERENCE", raising=False)
    p2 = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="auto")
    res2 = p2.synthesize("안녕하세요", voice="calm")
    assert res2.audio == MELO_AUDIO and res2.warning is None and adapter.calls == []
    assert p2.last_openvoice["reason"] == "no_reference_voice"

    # OPENVOICE_ENABLED=true인데 기준 음성이 없으면 조용히 넘기지 않고 이유를 남긴다
    p3 = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="true")
    res3 = p3.synthesize("안녕하세요", voice="calm")
    assert res3.audio == MELO_AUDIO
    assert res3.warning == "openvoice_fallback:melotts (no_reference_voice)"


def test_openvoice_consent_missing_or_not_installed_or_checkpoints_missing(monkeypatch, tmp_path):
    _install_fake_melo(monkeypatch)

    # 1) 동의 sidecar 없음 → 호출하지 않음
    _reference_env(monkeypatch, tmp_path, sidecar=None)
    adapter = FakeOpenVoiceAdapter()
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="true")
    res = p.synthesize("안녕하세요", voice="calm")
    assert res.audio == MELO_AUDIO and adapter.calls == []
    assert res.warning == "openvoice_fallback:melotts (consent_required)"

    # 2) sidecar의 consent가 false → 동의 미완료
    (tmp_path / "character.wav.consent.json").write_text(
        json.dumps({"consent": False, "source": "self_recorded"}), encoding="utf-8"
    )
    res2 = p.synthesize("안녕하세요", voice="calm")
    assert res2.warning == "openvoice_fallback:melotts (consent_required)" and adapter.calls == []

    # 3) 동의는 있는데 패키지 없음
    (tmp_path / "character.wav.consent.json").write_text(
        json.dumps({"consent": True, "source": "licensed"}), encoding="utf-8"
    )
    p2 = LocalVoiceProvider(
        openvoice_adapter=FakeOpenVoiceAdapter(installed=False), openvoice_enabled="true"
    )
    res3 = p2.synthesize("안녕하세요", voice="calm")
    assert res3.audio == MELO_AUDIO
    assert res3.warning == "openvoice_fallback:melotts (openvoice_not_installed)"

    # 4) 체크포인트 폴더 없음
    monkeypatch.setenv("VOICE_OPENVOICE_CHECKPOINTS", str(tmp_path / "missing"))
    adapter4 = FakeOpenVoiceAdapter()
    p3 = LocalVoiceProvider(openvoice_adapter=adapter4, openvoice_enabled="true")
    res4 = p3.synthesize("안녕하세요", voice="calm")
    assert res4.audio == MELO_AUDIO and adapter4.calls == []
    assert res4.warning == "openvoice_fallback:melotts (checkpoints_missing)"


def test_openvoice_timeout_falls_back_to_melotts_original(monkeypatch, tmp_path):
    import time

    _install_fake_melo(monkeypatch)
    _reference_env(monkeypatch, tmp_path)

    class SlowAdapter(FakeOpenVoiceAdapter):
        def convert(self, *a, **k):
            self.calls.append({"slow": True})
            time.sleep(0.3)
            return self.converted

    adapter = SlowAdapter()
    p = LocalVoiceProvider(
        openvoice_adapter=adapter, openvoice_enabled="auto", openvoice_timeout_s=0.05
    )
    res = p.synthesize("\uc548\ub155\ud558\uc138\uc694", voice="warm")
    assert res.provider == "local" and res.audio == MELO_AUDIO
    assert res.warning == "openvoice_fallback:melotts (timeout:0.05s)"
    assert p.last_openvoice["applied"] is False


def test_openvoice_empty_output_falls_back_to_melotts(monkeypatch, tmp_path):
    _install_fake_melo(monkeypatch)
    _reference_env(monkeypatch, tmp_path)
    adapter = FakeOpenVoiceAdapter(converted=b"")
    p = LocalVoiceProvider(openvoice_adapter=adapter, openvoice_enabled="auto")
    res = p.synthesize("안녕하세요", voice="calm")
    assert res.audio == MELO_AUDIO
    assert res.warning == "openvoice_fallback:melotts (empty_converted)"


# ── 백엔드 API + remote → local → stub 체인 ─────────────────────────────────


class RecorderOpener:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, req, timeout=None):
        self.urls.append(req.full_url)
        raise urllib.error.URLError("voice server down")


class LocalAudioFake:
    """local(MeloTTS) 대역 — 실제 패키지·모델 없이 체인 순서만 확인."""

    name = "local"

    def transcribe(self, *a, **k):
        from app.voice.provider import TranscriptionResult

        return TranscriptionResult(transcript="로컬 전사", duration_s=0.5, provider="local")

    def synthesize(self, text, **k):
        return SpeechResult(audio=MELO_AUDIO, content_type="audio/wav", provider="local")


def test_api_chain_recovers_remote_to_local_then_stub_and_never_calls_openai(client):
    opener = RecorderOpener()
    remote = RemoteVoiceProvider("https://voice.example", opener=opener)
    chain = FallbackChainProvider(
        [("remote", remote), ("local", LocalAudioFake()), ("stub", StubVoiceProvider())]
    )
    before = app.state.voice_provider
    app.state.voice_provider = chain
    try:
        r = client.post("/api/voice/briefing", json={"include_audio": True})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["provider"] == "local"  # remote 실패 → local(MeloTTS)
        assert body["warning"].startswith("fallback:local (from remote:tts_failed")
        r2 = client.post(
            "/api/voice/transcribe", files={"file": ("voice.wav", speech_wav(0.4), "audio/wav")}
        )
        assert r2.status_code == 200 and r2.json()["provider"] == "local"
    finally:
        app.state.voice_provider = before
    assert opener.urls and all(u == "https://voice.example/v1/synthesize" for u in opener.urls[:1])
    assert not any("api.openai.com" in u for u in opener.urls)


def test_api_chain_ends_at_stub_marker_for_browser_tts_then_text(client):
    opener = RecorderOpener()
    remote = RemoteVoiceProvider("https://voice.example", opener=opener)
    local_fail = LocalAudioFake()

    def _fail(*a, **k):
        raise VoiceProviderError("tts_failed", "local_down")

    local_fail.synthesize = _fail  # type: ignore[method-assign]
    chain = FallbackChainProvider(
        [("remote", remote), ("local", local_fail), ("stub", StubVoiceProvider())]
    )
    before = app.state.voice_provider
    app.state.voice_provider = chain
    try:
        r = client.post("/api/voice/briefing", json={"include_audio": True})
        assert r.status_code == 200, r.text
        body = r.json()
        # provider="stub" + warning → 프런트 speechOutcome이 fallback으로 보고
        # 브라우저 TTS → 글로 내려간다
        assert body["provider"] == "stub"
        assert body["warning"].startswith("fallback:stub (from remote:tts_failed, local:tts_failed")
    finally:
        app.state.voice_provider = before
    assert not any("api.openai.com" in u for u in opener.urls)


def test_capabilities_fallback_plan_covers_browser_and_text_after_server_failure(monkeypatch):
    monkeypatch.setattr(vp, "_local_available", lambda: False)
    from app.config import Settings
    from app.voice.capabilities import voice_capabilities

    settings = Settings(
        _env_file=None,
        openai_api_key="sk-test-key",
        voice_provider="auto",
        voice_server_url="https://voice.example",
    )
    p = make_voice_provider(settings)
    caps = voice_capabilities(p, settings)
    assert caps["provider"]["name"] == "remote" and caps["provider"]["available"] is True
    assert caps["fallback_plan"] == ["server", "browser", "text"]
    assert caps["browser_fallback"]["autoplay"] is False
    # 오류 계약의 복구 순서도 브라우저 음성 → 글
    assert caps["error_contract"]["tts_failed"]["recover"] == ["retry", "browser_voice", "text"]
    assert caps["error_contract"]["stt_failed"]["recover"] == ["retry", "browser_voice", "text"]
