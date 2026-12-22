"""서버 VAD 게이트 (Silero VAD → /api/voice/transcribe) 단위·API 테스트.

- VOICE_VAD_GATE auto|true|false 정책
- 무음이면 stt를 부르지 않고 조용히 transcript="" + vad 기록 (한도 차감 없음)
- 유음이면 그대로 전사 (vad 기록 포함)
- silero-vad 미설치·실패 시 auto는 그대로 통과, true는 음량 VAD로 폴백
- WAV(PCM16)가 아닌 업로드는 그대로 통과
"""

from __future__ import annotations

import io
import math
import struct
import sys
import types
import wave

import pytest

from app.config import get_settings
from app.main import app
from app.voice import audio, vad
from app.voice.adapters import SileroVadAdapter
from app.voice.provider import StubVoiceProvider


def _tone_wav(seconds: float = 0.5, rate: int = 8000, amp: int = 8000) -> bytes:
    n = int(rate * seconds)
    frames = b"".join(
        struct.pack("<h", int(amp * math.sin(2 * math.pi * 440 * i / rate))) for i in range(n)
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return buf.getvalue()


class CountingProvider(StubVoiceProvider):
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, data, content_type, filename, *, family=None, language=None):
        self.calls += 1
        return super().transcribe(data, content_type, filename, family=family, language=language)


@pytest.fixture
def use_provider():
    prev = app.state.voice_provider

    def _set(p):
        app.state.voice_provider = p

    yield _set
    app.state.voice_provider = prev


def _upload(c, data: bytes, filename="voice.wav", content_type="audio/wav"):
    return c.post("/api/voice/transcribe", files={"file": (filename, data, content_type)})


def _fake_silero(monkeypatch, prob: float, *, installed: bool = True) -> None:
    """Silero 판정만 바꾼다 (실제 모델 없이). analyze_auto는 실제 경로를 탄다."""
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: installed))

    class FakeModel:
        def __call__(self, tensor, sr):
            return types.SimpleNamespace(item=lambda: prob)

        def reset_states(self):
            pass

    fake_silero_mod = types.ModuleType("silero_vad")
    fake_silero_mod.load_silero_vad = lambda: FakeModel()
    fake_torch = types.ModuleType("torch")
    fake_torch.float32 = "f32"
    fake_torch.tensor = lambda xs, dtype=None: list(xs)
    monkeypatch.setitem(sys.modules, "silero_vad", fake_silero_mod)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)


# ---------------- gate 정책 ----------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "auto"),
        ("auto", "auto"),
        ("true", "true"),
        ("TRUE", "true"),
        ("1", "true"),
        ("on", "true"),
        ("false", "false"),
        ("0", "false"),
        ("off", "false"),
        ("weird", "auto"),
    ],
)
def test_gate_mode_parsing(monkeypatch, raw, expected):
    monkeypatch.delenv("VOICE_VAD_GATE", raising=False)
    assert vad.gate_mode(raw) == expected


def test_gate_auto_without_silero_is_pass_through(monkeypatch):
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    silent = audio.make_silence_wav(0.5)
    assert vad.gate(silent, mode="auto") is None  # Silero 없음 → 그대로 통과
    res = vad.gate(silent, mode="true")  # true는 음량 VAD로 게이트
    assert res is not None and res.backend == "energy_rms" and res.speech is False
    assert vad.gate(silent, mode="false") is None


def test_gate_auto_uses_silero_when_installed(monkeypatch):
    _fake_silero(monkeypatch, 0.0266)
    res = vad.gate(audio.make_silence_wav(0.5), mode="auto")
    assert res is not None and res.backend == "silero_vad" and res.speech is False
    assert res.speech_probability == pytest.approx(0.0266)

    _fake_silero(monkeypatch, 0.9999)
    res2 = vad.gate(_tone_wav(0.5), mode="auto")
    assert res2 is not None and res2.backend == "silero_vad" and res2.speech is True


def test_gate_true_with_energy_detects_tone_not_silence(monkeypatch):
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    silent = vad.gate(audio.make_silence_wav(0.5), mode="true")
    tone = vad.gate(_tone_wav(0.5), mode="true")
    assert silent is not None and silent.speech is False and silent.reason == "no_speech"
    assert tone is not None and tone.speech is True and tone.reason == "speech_detected"


def test_gate_skips_non_wav_container(monkeypatch):
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    webm = audio.stub_payload("안녕", family="webm")
    assert vad.gate(webm, mode="true") is None  # 판단 불가 → 그대로 통과


# ---------------- API: /api/voice/transcribe ----------------


def test_transcribe_no_speech_skips_stt_and_budget(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    _fake_silero(monkeypatch, 0.0266)
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "auto", raising=False)
    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 1, raising=False)

    silent = audio.stub_payload("이 말은 전사되면 안 돼요", seconds=0.5)
    r = _upload(client, silent)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "" and body["provider"] == "stub"
    assert body["warning"] is None  # 화면은 '말소리를 듣지 못했어요'로 조용히 안내
    assert body["vad"]["checked"] is True and body["vad"]["speech"] is False
    assert body["vad"]["reason"] == "no_speech" and body["vad"]["backend"] == "silero_vad"
    assert body["vad"]["skipped_stt"] is True
    assert body["vad"]["probability"] == pytest.approx(0.0266)
    assert provider.calls == 0  # stt 호출 없음
    assert body["size_bytes"] == len(silent) and body["format"] == "wav"

    # 무음은 음성 한도를 차감하지 않는다 (한도 1인데 다음 유음 요청이 200)
    _fake_silero(monkeypatch, 0.9999)
    r2 = _upload(client, _tone_wav(0.5))
    assert r2.status_code == 200, r2.text
    assert r2.json()["vad"]["speech"] is True and r2.json()["vad"]["skipped_stt"] is False
    assert provider.calls == 1


def test_transcribe_with_silero_speech_passes_with_vad_record(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    _fake_silero(monkeypatch, 0.9999)
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "auto", raising=False)
    r = _upload(client, audio.stub_payload("내 이용권 남은 횟수 알려줘", seconds=0.5))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "내 이용권 남은 횟수 알려줘"
    assert body["vad"]["speech"] is True and body["vad"]["backend"] == "silero_vad"
    assert provider.calls == 1


def test_transcribe_auto_without_silero_passes_through_unchanged(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "auto", raising=False)
    r = _upload(client, audio.stub_payload("오늘 알림 알려줘", seconds=0.5))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "오늘 알림 알려줘" and body["vad"] is None
    assert provider.calls == 1


def test_transcribe_gate_true_uses_energy_when_silero_missing(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "true", raising=False)

    silent = _upload(client, audio.make_silence_wav(0.5))
    assert silent.status_code == 200
    assert silent.json()["transcript"] == ""
    assert silent.json()["vad"]["backend"] == "energy_rms"
    assert silent.json()["vad"]["skipped_stt"] is True and provider.calls == 0

    tone = _upload(client, _tone_wav(0.5))
    assert tone.status_code == 200
    assert tone.json()["vad"]["speech"] is True and provider.calls == 1


def test_transcribe_gate_false_never_gates(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    _fake_silero(monkeypatch, 0.0266)
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "false", raising=False)
    r = _upload(client, audio.stub_payload("이 말은 전사돼야 해요", seconds=0.5))
    assert r.status_code == 200 and r.json()["transcript"] == "이 말은 전사돼야 해요"
    assert r.json()["vad"] is None and provider.calls == 1


def test_transcribe_gate_true_passes_non_wav(client, use_provider, monkeypatch):
    provider = CountingProvider()
    use_provider(provider)
    monkeypatch.setattr(SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "true", raising=False)
    webm = audio.stub_payload("웹엠 업로드", family="webm")
    r = _upload(client, webm, filename="voice.webm", content_type="audio/webm")
    assert r.status_code == 200, r.text
    assert r.json()["transcript"] == "웹엠 업로드" and r.json()["vad"] is None
    assert provider.calls == 1


def test_capabilities_reports_vad_gate(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_vad_gate", "true", raising=False)
    r = client.get("/api/voice/capabilities")
    assert r.status_code == 200
    gate = r.json()["vad"]["gate"]
    assert gate["mode"] == "true" and gate["endpoint"] == "POST /api/voice/transcribe"
    assert gate["non_wav"] == "pass_through"
