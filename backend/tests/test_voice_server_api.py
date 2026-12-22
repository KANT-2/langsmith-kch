"""독립 음성 서버(voice_server/) 엔드포인트 계약 — 가짜 엔진으로 정책·폴백·프리셋·스트림 검증.

- /health/live · /health/ready(콜드스타트 503 warming_up → 200 ready/degraded)
- /v1/transcribe: Silero VAD 무음 게이트(무음이면 whisper 미호출) · 전사 · 업로드 검증
- /v1/synthesize: MeloTTS → OpenVoice V2 배선 · 프리셋(speed·tau) · OpenVoice 실패/타임아웃 시
  MeloTTS 원본 자동 폴백 · MeloTTS 실패 시 503/502 + fallback_chain(browser_tts→text)
- /v1/synthesize/stream: NDJSON(meta → audio_chunk… → done/error)
"""

from __future__ import annotations

import base64
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from voice_server.app import create_app
from voice_server.errors import EngineError
from voice_server.voices import ReferenceVoiceStore

from tests._voice_server_helpers import (
    FakeOpenVoice,
    FakeStt,
    FakeTts,
    make_config,
    register_reference,
    silence_wav,
    speech_wav,
)


def _app(tmp_path, *, stt=None, tts=None, openvoice=None, run_preload=False, **cfg_kw):
    cfg = make_config(tmp_path, **cfg_kw)
    return create_app(
        cfg,
        stt=stt or FakeStt(),
        tts=tts or FakeTts(),
        openvoice=openvoice or FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        mutate_env=False,
        run_preload=run_preload,
    )


def _wait_ready(client, timeout_s: float = 3.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        last = client.get("/health/ready")
        if last.status_code != 503:
            return last
        time.sleep(0.02)
    return last


# ── health ───────────────────────────────────────────────────────────────────


def test_health_live_and_ready_report_engines_cache_memory_and_limits(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        live = c.get("/health/live")
        assert live.status_code == 200
        assert live.json()["status"] == "alive" and live.headers["x-request-id"].startswith("vr-")

        ready = c.get("/health/ready")
        assert ready.status_code == 200
        body = ready.json()
        assert body["status"] == "ready" and body["warming"] is False
        assert body["cold_start"]["preload"] == []
        assert set(body["engines"]) == {"stt", "vad", "tts", "openvoice"}
        assert body["engines"]["stt"]["loaded"] is False
        assert body["engines"]["tts"]["name"] == "melotts-kr"
        assert body["cache"]["cache_dir"] == str(tmp_path / "cache")
        assert body["cache"]["openvoice_checkpoints"].endswith("checkpoints_v2/converter")
        assert body["memory"]["rss_mb"] > 0 and body["memory"]["peak_rss_mb"] > 0
        assert body["limits"]["max_concurrency"] == 1 and body["limits"]["max_queue"] == 4
        assert body["auth_enabled"] is False
        assert body["device"] == "cpu"
        assert body["openvoice_enabled"] == "auto" and body["profile_default"] == "calm"


def test_cold_start_returns_503_warming_up_until_preload_finishes(tmp_path):
    load_event = threading.Event()
    stt = FakeStt(load_event=load_event)
    app = _app(tmp_path, stt=stt, preload_models="stt", run_preload=True)
    with TestClient(app) as c:
        warming = c.get("/health/ready")
        assert warming.status_code == 503
        body = warming.json()
        assert body["status"] == "warming_up" and body["warming"] is True
        assert body["cold_start"]["preload"] == ["stt"] and body["cold_start"]["loading"] == "stt"

        r_syn = c.post("/v1/synthesize", json={"text": "안녕하세요"})
        assert r_syn.status_code == 503
        assert r_syn.json()["error"] == "warming_up"
        assert r_syn.json()["fallback_chain"] == ["browser_tts", "text"]
        assert r_syn.headers.get("retry-after") == "5"

        r_stt = c.post("/v1/transcribe", files={"file": ("a.wav", speech_wav(0.4), "audio/wav")})
        assert r_stt.status_code == 503
        assert r_stt.json()["fallback_chain"] == ["browser_stt", "text"]

        load_event.set()
        ready = _wait_ready(c)
        assert ready.status_code == 200
        done = ready.json()
        assert done["status"] == "ready" and done["warming"] is False
        assert done["cold_start"]["loaded"] == {"stt": True}
        assert done["cold_start"]["errors"] == {}
        assert done["engines"]["stt"]["loaded"] is True
        assert stt.loaded is True


def test_ready_response_stays_consistent_when_preload_finishes_midway(tmp_path, monkeypatch):
    """응답을 만드는 도중 준비가 끝나도 상태 코드와 본문이 서로 어긋나지 않는다."""
    app = _app(tmp_path)
    with TestClient(app) as c:
        app.state.warm["warming"] = True

        def finish_midway():
            app.state.warm["warming"] = False
            return 1.0

        monkeypatch.setattr("voice_server.app.rss_mb", finish_midway)
        during = c.get("/health/ready")
        body = during.json()
        assert during.status_code == 503
        assert body["status"] == "warming_up"
        assert body["warming"] is True and body["cold_start"]["warming"] is True

        after = c.get("/health/ready")
        assert after.status_code == 200
        assert after.json()["status"] == "ready" and after.json()["warming"] is False


def test_preload_failure_is_reported_as_degraded_not_ready(tmp_path):
    tts = FakeTts(load_error=RuntimeError("OOM: memory allocation failed"))
    app = _app(tmp_path, tts=tts, preload_models="stt,tts", run_preload=True)
    with TestClient(app) as c:
        ready = _wait_ready(c)
        assert ready.status_code == 200
        body = ready.json()
        assert body["status"] == "degraded"
        assert body["cold_start"]["loaded"] == {"stt": True}
        assert body["cold_start"]["errors"]["tts"]["code"] == "RuntimeError"
        assert "OOM" in body["cold_start"]["errors"]["tts"]["detail"]


# ── /v1/transcribe ───────────────────────────────────────────────────────────


def test_transcribe_silence_is_skipped_by_vad_without_calling_whisper(tmp_path):
    vad = {
        "checked": True,
        "speech": False,
        "reason": "no_speech",
        "backend": "silero_vad",
        "probability": 0.02,
        "frames": 30,
        "speech_ms": 0,
    }
    stt = FakeStt(vad=vad)
    app = _app(tmp_path, stt=stt)
    with TestClient(app) as c:
        r = c.post("/v1/transcribe", files={"file": ("a.wav", silence_wav(0.6), "audio/wav")})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["transcript"] == "" and body["skipped_stt"] is True
        assert body["provider"] == "voice_server" and body["vad"]["speech"] is False
        assert body["vad"]["backend"] == "silero_vad" and body["duration_s"] == 0.6
        assert stt.transcribe_calls == [] and len(stt.vad_calls) == 1


def test_transcribe_speech_calls_whisper_with_language(tmp_path):
    stt = FakeStt(transcript="이용권 기한이 사흘 남았어요")
    app = _app(tmp_path, stt=stt)
    wav = speech_wav(0.5)
    with TestClient(app) as c:
        r = c.post(
            "/v1/transcribe",
            files={"file": ("voice.wav", wav, "audio/wav")},
            data={"language": "ko"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["transcript"] == "이용권 기한이 사흘 남았어요"
        assert body["skipped_stt"] is False and body["language"] == "ko"
        assert body["model"] == "small" and body["duration_s"] == 1.25
        assert body["transcribe_ms"] == 12.5
        assert stt.transcribe_calls == [{"size": len(wav), "language": "ko"}]


def test_transcribe_rejects_empty_and_oversized_uploads(tmp_path):
    app = _app(tmp_path, max_audio_bytes=64)
    with TestClient(app) as c:
        empty = c.post("/v1/transcribe", files={"file": ("a.wav", b"", "audio/wav")})
        assert empty.status_code == 422
        assert empty.json()["error"] == "empty_audio"
        assert empty.json()["fallback_chain"] == ["browser_stt", "text"]

        big = c.post("/v1/transcribe", files={"file": ("a.wav", speech_wav(0.5), "audio/wav")})
        assert big.status_code == 413 and big.json()["error"] == "audio_too_large"


def test_transcribe_engine_unavailable_is_503_with_browser_stt_fallback(tmp_path):
    err = EngineError(
        "stt_unavailable",
        "faster_whisper가 설치되어 있지 않아요",
        stage="stt",
        engine="faster-whisper",
    )
    stt = FakeStt(transcribe_error=err)
    app = _app(tmp_path, stt=stt)
    with TestClient(app) as c:
        r = c.post("/v1/transcribe", files={"file": ("a.wav", speech_wav(0.4), "audio/wav")})
        assert r.status_code == 503
        body = r.json()
        assert body["error"] == "stt_unavailable"
        assert body["fallback_chain"] == ["browser_stt", "text"]


# ── /v1/synthesize ───────────────────────────────────────────────────────────


def _register(client, **kw):
    r = register_reference(client, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def test_synthesize_wires_melotts_to_openvoice_with_profile_preset(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        _register(c)
        r = c.post("/v1/synthesize", json={"text": "안녕하세요, 떼돈이에요.", "profile": "warm"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["provider"] == "voice_server"
        assert body["engine"] == "melotts+openvoice"
        assert body["engine_chain"] == ["melotts", "openvoice"]
        assert body["fallback_chain"] == ["melotts", "browser_tts", "text"]
        assert base64.b64decode(body["audio_base64"]) == ov.converted
        profile = body["voice_profile"]
        assert profile["key"] == "warm" and profile["emotion"] == "reassuring"
        assert profile["speed"] == 0.95 and profile["tau"] == 0.35 and profile["pitch"] == 0.02
        assert body["openvoice"]["applied"] is True and body["openvoice"]["reason"] == "applied"
        assert body["openvoice"]["tau"] == 0.35 and body["warning"] is None
        assert body["sample_rate"] == 16000 and body["duration_s"] == 0.4
        assert body["request_id"] and body["content_type"] == "audio/wav"
        assert tts.calls == [{"text": "안녕하세요, 떼돈이에요.", "speed": 0.95}]
        assert len(ov.calls) == 1 and ov.calls[0]["tau"] == pytest.approx(0.35)
        assert ov.calls[0]["src"] == len(tts.audio) and ov.calls[0]["ref"] == len(speech_wav(1.0))


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"profile": "calm"}, ("calm", "neutral", 0.97, 0.30)),
        ({"profile": "neutral"}, ("calm", "neutral", 0.97, 0.30)),
        ({"emotion": "reassuring"}, ("warm", "reassuring", 0.95, 0.35)),
        ({"emotion": "alert"}, ("urgent", "alert", 1.08, 0.25)),
        ({"profile": "thinking"}, ("thinking", "briefing", 0.93, 0.30)),
        ({"style": "careful"}, ("urgent", "alert", 1.08, 0.25)),
        ({"style": "bright"}, ("warm", "reassuring", 0.95, 0.35)),
        ({"style": "relief"}, ("warm", "reassuring", 0.95, 0.35)),
        ({}, ("calm", "neutral", 0.97, 0.30)),
    ],
)
def test_synthesize_resolves_profile_aliases_into_speed_and_tau(tmp_path, payload, expected):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        _register(c)
        r = c.post("/v1/synthesize", json={"text": "문장", **payload})
        assert r.status_code == 200, r.text
        profile = r.json()["voice_profile"]
        assert (profile["key"], profile["emotion"], profile["speed"], profile["tau"]) == expected
        assert tts.calls[-1]["speed"] == expected[2]
        assert ov.calls[-1]["tau"] == pytest.approx(expected[3])


def test_synthesize_speed_and_tau_overrides_are_applied(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        _register(c)
        r = c.post(
            "/v1/synthesize", json={"text": "문장", "profile": "calm", "speed": 1.1, "tau": 0.4}
        )
        assert r.status_code == 200
        profile = r.json()["voice_profile"]
        assert profile["key"] == "calm" and profile["speed"] == 1.1 and profile["tau"] == 0.4
        assert tts.calls[-1]["speed"] == 1.1 and ov.calls[-1]["tau"] == pytest.approx(0.4)


def test_synthesize_rejects_unknown_profile_too_long_text_and_extra_fields(tmp_path):
    app = _app(tmp_path, max_text_chars=20)
    with TestClient(app) as c:
        bad = c.post("/v1/synthesize", json={"text": "문장", "profile": "excited"})
        assert bad.status_code == 422
        assert bad.json()["error"] == "unknown_profile"
        assert bad.json()["allowed"] == ["calm", "warm", "urgent", "thinking"]
        assert bad.json()["fallback_chain"] == ["browser_tts", "text"]

        long = c.post("/v1/synthesize", json={"text": "가" * 21})
        assert long.status_code == 422 and long.json()["error"] == "text_too_long"

        extra = c.post("/v1/synthesize", json={"text": "문장", "model": "gpt-expensive"})
        assert extra.status_code == 422 and extra.json()["error"] == "validation_error"


def test_synthesize_openvoice_failure_falls_back_to_melotts_original(tmp_path):
    tts = FakeTts()
    ov = FakeOpenVoice(error=EngineError("voice_conversion_failed", "boom", status_code=500))
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        _register(c)
        r = c.post("/v1/synthesize", json={"text": "안녕하세요", "profile": "calm"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["engine"] == "melotts" and body["engine_chain"] == ["melotts", "openvoice"]
        assert base64.b64decode(body["audio_base64"]) == tts.audio  # MeloTTS 원본 그대로
        assert body["openvoice"]["applied"] is False
        assert body["openvoice"]["reason"] == "conversion_failed:voice_conversion_failed"
        assert (
            body["warning"]
            == "openvoice_fallback:melotts (conversion_failed:voice_conversion_failed)"
        )
        assert [s["ok"] for s in body["steps"]] == [True, False]


def test_synthesize_openvoice_timeout_falls_back_to_melotts_original(tmp_path):
    tts = FakeTts()
    ov = FakeOpenVoice(delay_s=0.4)
    app = _app(tmp_path, tts=tts, openvoice=ov, openvoice_timeout_s=0.05)
    with TestClient(app) as c:
        _register(c)
        started = time.time()
        r = c.post("/v1/synthesize", json={"text": "안녕하세요"})
        elapsed = time.time() - started
        assert r.status_code == 200, r.text
        assert elapsed < 0.35  # 변환 전체를 기다리지 않고 타임아웃 시점에 원본으로 폴백
        body = r.json()
        assert body["engine"] == "melotts"
        assert base64.b64decode(body["audio_base64"]) == tts.audio
        assert body["openvoice"]["applied"] is False
        assert body["openvoice"]["reason"] == "timeout:0.05s"
        assert "timeout" in body["warning"]


def test_synthesize_without_registered_reference_skips_openvoice(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        r = c.post("/v1/synthesize", json={"text": "안녕하세요"})
        assert r.status_code == 200
        body = r.json()
        assert body["engine"] == "melotts" and body["warning"] is None
        assert body["openvoice"]["applied"] is False
        assert body["openvoice"]["reason"] == "no_reference_voice"
        assert ov.calls == []


def test_synthesize_reference_voice_selection_and_tamper_detection(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    with TestClient(app) as c:
        # 없는 id를 명시하면 경고와 함께 MeloTTS로 폴백
        miss = c.post("/v1/synthesize", json={"text": "문장", "reference_voice_id": "nobody"})
        assert miss.status_code == 200
        assert miss.json()["openvoice"]["reason"] == "reference_not_registered_or_consent_invalid"
        assert "openvoice_fallback:melotts" in miss.json()["warning"]

        _register(c, voice_id="char-a")
        _register(c, voice_id="char-b")
        # 기준 음성이 2개면 명시 필요
        amb = c.post("/v1/synthesize", json={"text": "문장"})
        assert amb.json()["openvoice"]["reason"] == "reference_voice_id_required"
        assert amb.json()["warning"] is None and ov.calls == []

        ok = c.post("/v1/synthesize", json={"text": "문장", "reference_voice_id": "char-b"})
        assert ok.json()["engine"] == "melotts+openvoice"
        assert ok.json()["openvoice"]["reference_voice_id"] == "char-b"

        # 저장된 WAV가 바뀌면 sha256이 맞지 않아 쓰지 않는다
        (tmp_path / "refs" / "char-b.wav").write_bytes(speech_wav(1.0) + b"tampered")
        tampered = c.post("/v1/synthesize", json={"text": "문장", "reference_voice_id": "char-b"})
        assert tampered.json()["engine"] == "melotts"
        assert tampered.json()["openvoice"]["reason"] == (
            "reference_not_registered_or_consent_invalid"
        )


def test_synthesize_openvoice_disabled_or_unavailable_is_honestly_skipped(tmp_path):
    tts = FakeTts()
    app = _app(tmp_path, tts=tts, openvoice=FakeOpenVoice(installed=False))
    with TestClient(app) as c:
        _register(c)
        off = c.post("/v1/synthesize", json={"text": "문장", "openvoice": "false"})
        assert off.json()["openvoice"]["reason"] == "disabled"
        assert off.json()["warning"] is None

        unavailable = c.post("/v1/synthesize", json={"text": "문장", "openvoice": "auto"})
        body = unavailable.json()
        assert body["engine"] == "melotts" and base64.b64decode(body["audio_base64"]) == tts.audio
        assert body["openvoice"]["reason"] == "openvoice_unavailable:openvoice_not_installed"
        assert body["warning"] == (
            "openvoice_fallback:melotts (openvoice_unavailable:openvoice_not_installed)"
        )


def test_synthesize_melotts_failure_returns_503_or_502_with_browser_tts_fallback(tmp_path):
    unavailable = FakeTts(
        error=EngineError("tts_unavailable", "MeloTTS가 설치되어 있지 않아요", stage="tts")
    )
    app = _app(tmp_path, tts=unavailable)
    with TestClient(app) as c:
        r = c.post("/v1/synthesize", json={"text": "안녕하세요"})
        assert r.status_code == 503
        body = r.json()
        assert body["error"] == "tts_unavailable"
        assert body["fallback_chain"] == ["browser_tts", "text"]

    failed = FakeTts(error=EngineError("tts_failed", "합성 실패", status_code=502, stage="tts"))
    app2 = _app(tmp_path, tts=failed)
    with TestClient(app2) as c:
        r2 = c.post("/v1/synthesize", json={"text": "안녕하세요"})
        assert r2.status_code == 502 and r2.json()["error"] == "tts_failed"
        assert r2.json()["fallback_chain"] == ["browser_tts", "text"]


# ── /v1/synthesize/stream ────────────────────────────────────────────────────


def _ndjson(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_stream_emits_meta_per_sentence_audio_chunks_and_done(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    app = _app(tmp_path, tts=tts, openvoice=ov)
    text = "첫 문장이에요. 둘째 문장이에요! 셋째 문장이에요?"
    with TestClient(app) as c:
        _register(c)
        r = c.post("/v1/synthesize/stream", json={"text": text, "profile": "thinking"})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/x-ndjson")
        assert r.headers["x-voice-stream-id"].startswith("vs-")
        events = _ndjson(r.text)
        assert [e["type"] for e in events] == [
            "meta",
            "audio_chunk",
            "audio_chunk",
            "audio_chunk",
            "done",
        ]
        meta = events[0]
        assert meta["chunks"] == 3 and meta["voice_profile"]["key"] == "thinking"
        assert meta["voice_profile"]["speed"] == 0.93
        assert meta["fallback_chain"] == ["melotts", "browser_tts", "text"]
        chunks = events[1:4]
        assert [e["text"] for e in chunks] == [
            "첫 문장이에요.",
            "둘째 문장이에요!",
            "셋째 문장이에요?",
        ]
        assert [e["index"] for e in chunks] == [0, 1, 2]
        assert all(base64.b64decode(e["audio_base64"]) == ov.converted for e in chunks)
        assert all(
            e["provider"] == "voice_server" and e["engine"] == "melotts+openvoice" for e in chunks
        )
        assert all(e["openvoice"]["applied"] is True for e in chunks)
        done = events[-1]
        assert done["audio_chunks"] == 3 and done["engine"] == "melotts+openvoice"
        assert done["cancelled"] is False and done["warning"] is None
        assert [call["text"] for call in tts.calls] == [e["text"] for e in chunks]
        assert [call["speed"] for call in tts.calls] == [0.93, 0.93, 0.93]
        # 스트림이 끝나면 동시성 슬롯은 반드시 풀려 있다
        snap = app.state.gate.snapshot()
        assert snap["in_flight"] == 0 and snap["waiting"] == 0


def test_stream_reports_error_event_then_done_when_tts_fails(tmp_path):
    tts = FakeTts(error=EngineError("tts_failed", "합성 실패", status_code=502, stage="tts"))
    app = _app(tmp_path, tts=tts)
    with TestClient(app) as c:
        r = c.post("/v1/synthesize/stream", json={"text": "첫 문장. 둘째 문장."})
        assert r.status_code == 200
        events = _ndjson(r.text)
        assert [e["type"] for e in events] == ["meta", "error", "done"]
        err = events[1]
        assert err["error"] == "tts_failed" and err["index"] == 0
        assert err["fallback_chain"] == ["browser_tts", "text"]
        assert events[-1]["audio_chunks"] == 0
        assert app.state.gate.snapshot()["in_flight"] == 0
