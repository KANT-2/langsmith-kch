"""0원 무료 음성 — HF 무료 Gradio Space 앱 · Gradio 어댑터 · edge-tts 폴백 계약.

- 추가 비용 0원: 유료 음성 API 자동 전환 0건 · API 키 0개 · 유료 GPU 없음(CPU만).
- ``gradio_app``: 지연 로딩(첫 요청에 한 번) · 메모리 가드(torch 스레드 2 · env · gc ·
  low_cpu_mem_usage) · 동시 요청 1(게이트 429/503/504) · 휴면/콜드스타트 상태 ·
  REST(/health · /synthesize · /transcribe · /voices/reference) · 기존 voices 동의 게이트 재사용.
- ``RemoteVoiceProvider``: fastapi(/v1/*) · gradio(무료 Space REST) · gradio_call
  (/gradio_api/call → SSE) 세 모드 + auto(*.hf.space) + health() 콜드스타트 읽기 +
  스트림 1청크 폴백.
- ``EdgeTTSEngine``: 선택 0원 폴백(비공식 · 기본 꺼짐) 단위 검증.
"""

from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
import urllib.error
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from voice_server.engines.edge_tts import (
    EDGE_FALLBACK_NOTE,
    PROFILE_VOICES,
    EdgeTTSEngine,
    pitch_from_hint,
    rate_from_speed,
)
from voice_server.errors import EngineError, VoiceServerError
from voice_server.gradio_app import (
    FREE_IDLE_SLEEP_HOURS,
    KEEP_ALIVE_HINT,
    GradioUnavailable,
    GradioVoiceService,
    LazyLoader,
    MemoryGuard,
    create_gradio_api_app,
    create_gradio_app,
)
from voice_server.limits import ThreadGate
from voice_server.schemas import SynthesizeRequest
from voice_server.voices import ReferenceVoiceStore

from app.config import Settings
from app.voice import provider as vp
from app.voice.preferences import STYLES
from app.voice.provider import make_voice_provider
from app.voice.remote_provider import (
    FallbackChainProvider,
    RemoteVoiceProvider,
    RemoteVoiceProviderError,
    detect_api_mode,
    normalize_api_mode,
)
from tests._voice_server_helpers import (
    FakeOpenVoice,
    FakeStt,
    FakeTts,
    make_config,
    silence_wav,
    speech_wav,
)

AUDIO = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 16 + b"data" + b"\x01\x02" * 40
REPO_ROOT = Path(__file__).resolve().parents[2]


# ── 공용 도우미 ──────────────────────────────────────────────────────────────


def _service(tmp_path: Path, *, stt=None, tts=None, openvoice=None, guard=None, **kw):
    service_kw = {key: kw.pop(key) for key in ("edge_tts", "edge_tts_fallback") if key in kw}
    cfg = make_config(tmp_path, **kw)
    return GradioVoiceService(
        cfg,
        stt=stt if stt is not None else FakeStt(),
        tts=tts if tts is not None else FakeTts(),
        openvoice=openvoice if openvoice is not None else FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        guard=guard or MemoryGuard(env={}, torch_loader=lambda: None),
        **service_kw,
    )


class FakeResponse:
    def __init__(self, body: bytes = b"", *, lines: list[bytes] | None = None) -> None:
        self.body = body
        self.lines = lines
        self.status = 200

    def read(self, _n: int = -1) -> bytes:
        return self.body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def __iter__(self):
        return iter(self.lines if self.lines is not None else self.body.splitlines(keepends=True))


class ScriptedOpener:
    """요청을 기록하고 미리 정한 응답(또는 예외)을 순서대로 돌려준다."""

    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, req, timeout=None):
        self.requests.append(
            {
                "url": req.full_url,
                "headers": {k.lower(): v for k, v in req.header_items()},
                "data": req.data,
                "method": req.get_method(),
                "timeout": timeout,
            }
        )
        nxt = self.responses.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return nxt


def _json_response(payload: dict) -> FakeResponse:
    return FakeResponse(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _synth_body(**kw) -> dict:
    return {
        "audio_base64": base64.b64encode(AUDIO).decode("ascii"),
        "content_type": "audio/wav",
        "provider": "voice_server_gradio",
        "engine": "melotts",
        "duration_s": 0.4,
        "warning": None,
        **kw,
    }


def _register_reference(client, *, voice_id: str = "ttedon", wav: bytes | None = None, **fields):
    """gradio_app의 /voices/reference 라우트로 기준 음성 등록(동의·권한 4개 기본 채움)."""
    form: dict[str, str] = {
        "voice_id": voice_id,
        "consent_confirmed": "true",
        "owner": "고나경",
        "license": "self_recorded",
        "purpose": "떼돈 캐릭터 음성 안내(본인 녹음)",
    }
    form.update({k: str(v) for k, v in fields.items()})
    files = {"file": ("reference.wav", wav if wav is not None else speech_wav(1.0), "audio/wav")}
    return client.post("/voices/reference", data=form, files=files)


def _settings(**kw) -> Settings:
    base = {
        "openai_api_key": "",
        "voice_provider": "auto",
        "voice_server_url": "",
        "voice_server_token": "",
        "voice_server_api": "auto",
        "voice_profile_default": "calm",
        "openvoice_enabled": "auto",
    }
    return Settings(_env_file=None, **{**base, **kw})


# ── 메모리 가드 ──────────────────────────────────────────────────────────────


def test_memory_guard_sets_two_torch_threads_env_and_gc(monkeypatch):
    calls: list[int] = []

    class FakeTorch:
        @staticmethod
        def set_num_threads(n: int) -> None:
            calls.append(n)

    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    monkeypatch.delenv("MKL_NUM_THREADS", raising=False)
    guard = MemoryGuard(
        env={"OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}, torch_loader=lambda: FakeTorch
    )
    applied = guard.apply()
    assert applied["torch_threads"] == 2 and calls == [2]
    assert os.environ["OMP_NUM_THREADS"] == "2" and os.environ["MKL_NUM_THREADS"] == "2"
    assert guard.collect() > 0
    snap = guard.snapshot()
    assert snap["gc_collections"] == 1 and snap["low_cpu_mem_usage"] is True
    assert snap["env"]["OMP_NUM_THREADS"] == "2"


def test_memory_guard_keeps_existing_env_and_reports_honestly(monkeypatch):
    monkeypatch.setenv("OMP_NUM_THREADS", "8")

    class BrokenTorch:
        @staticmethod
        def set_num_threads(_n: int) -> None:
            raise RuntimeError("no torch threads")

    guard = MemoryGuard(env={"OMP_NUM_THREADS": "2"}, torch_loader=lambda: BrokenTorch)
    applied = guard.apply()
    assert os.environ["OMP_NUM_THREADS"] == "8"  # 이미 있는 값을 덮지 않는다
    assert applied["torch_threads"] is None  # 못 하면 None으로 정직하게


def test_low_cpu_mem_usage_only_passed_to_loaders_that_accept_it():
    guard = MemoryGuard(env={}, torch_loader=lambda: None)

    def from_pretrained_like(name, *, low_cpu_mem_usage=False):
        return name, low_cpu_mem_usage

    def plain_loader():
        return "plain"

    assert guard.load_kwargs_for(from_pretrained_like) == {"low_cpu_mem_usage": True}
    assert guard.load_kwargs_for(plain_loader) == {}
    assert guard.load_kwargs_for(None) == {}
    guard.note_low_cpu_mem_usage(True)
    assert guard.snapshot()["low_cpu_mem_usage_passed"] == 1


def test_lazy_loader_passes_low_cpu_mem_usage_when_loader_accepts_it():
    loaded: list[bool] = []

    class KwargsEngine:
        loaded = False

        def load(self, *, low_cpu_mem_usage: bool = False) -> None:
            loaded.append(low_cpu_mem_usage)
            self.loaded = True

    guard = MemoryGuard(env={}, torch_loader=lambda: None)
    loader = LazyLoader(stt=FakeStt(), tts=KwargsEngine(), openvoice=FakeOpenVoice(), guard=guard)
    loader.ensure("tts")
    loader.ensure("tts")
    assert loaded == [True]
    assert loader.load_events == ["tts"]
    assert guard.low_cpu_mem_usage_passed == 1


def test_lazy_loader_records_error_and_retries_next_time():
    class BrokenEngine:
        loaded = False

        def __init__(self) -> None:
            self.calls = 0

        def load(self) -> None:
            self.calls += 1
            if self.calls == 1:
                raise EngineError("tts_load_failed", "첫 로드 실패", status_code=503, stage="tts")
            self.loaded = True

    engine = BrokenEngine()
    loader = LazyLoader(
        stt=FakeStt(), tts=engine, openvoice=FakeOpenVoice(), guard=MemoryGuard(env={})
    )
    with pytest.raises(EngineError):
        loader.ensure("tts")
    snap = loader.snapshot()["tts"]
    assert snap["loaded"] is False and snap["error"]["code"] == "tts_load_failed"
    loader.ensure("tts")
    snap2 = loader.snapshot()["tts"]
    assert snap2["loaded"] is True and snap2["error"] is None and engine.calls == 2


# ── 지연 로딩 · health · 무료 제약 ───────────────────────────────────────────


def test_lazy_loading_only_on_first_request_and_health_reports_cold_start(tmp_path):
    tts = FakeTts()
    loads = {"count": 0}
    original = tts.load

    def counting_load() -> None:
        loads["count"] += 1
        original()

    tts.load = counting_load  # type: ignore[method-assign]
    svc = _service(tmp_path, tts=tts)
    with TestClient(create_gradio_api_app(svc)) as c:
        h = c.get("/health").json()
        assert h["status"] == "cold_start" and h["cold_start"]["first_request"] is True
        assert h["cold_start"]["models_loaded"] is False
        assert loads["count"] == 0  # health는 모델을 불러오지 않는다
        r1 = c.post("/synthesize", json={"text": "안녕하세요, 떼돈이에요."})
        r2 = c.post("/synthesize", json={"text": "두 번째 문장이에요."})
        assert r1.status_code == 200 and r2.status_code == 200
        assert loads["count"] == 1  # 두 번 불려도 한 번만
        h2 = c.get("/health").json()
        assert h2["status"] == "ready" and h2["cold_start"]["models_loaded"] is True
        assert h2["cold_start"]["models"]["tts"]["loaded"] is True
        assert h2["cold_start"]["models"]["stt"]["loaded"] is False  # 전사를 안 했으면 아직
        assert h2["requests"]["synthesize"] == 2


def test_health_reports_free_constraints_sleep_hint_and_zero_cost(tmp_path):
    svc = _service(tmp_path)
    body = svc.health()
    assert body["status"] == "cold_start" and body["transport"] == "hf-gradio-free"
    assert body["free"] == {
        "paid_apis": [],
        "paid_gpu": False,
        "hf_pro_required": False,
        "user_api_keys_required": 0,
        "cost_krw": 0,
    }
    assert body["idle_sleep"]["free_hardware_sleep_hours"] == 48 == FREE_IDLE_SLEEP_HOURS
    assert body["idle_sleep"]["auto_wake_on_visit"] is True
    assert body["idle_sleep"]["keep_alive_hint"] == KEEP_ALIVE_HINT
    assert "48시간" in KEEP_ALIVE_HINT
    assert body["device"] == "cpu"
    assert body["memory"]["rss_mb"] > 0 and body["memory"]["peak_rss_mb"] > 0
    assert body["limits"]["max_concurrency"] == 1
    assert body["memory_guard"]["low_cpu_mem_usage"] is True
    assert body["edge_tts_fallback"]["enabled"] is False
    assert body["edge_tts_fallback"]["unofficial"] is True
    assert body["cache"]["cache_dir"] == str(tmp_path / "cache")


def test_gradio_service_forces_cpu_even_if_device_setting_says_cuda(tmp_path):
    cfg = make_config(tmp_path, device="cuda:0")
    svc = GradioVoiceService(
        cfg,
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        guard=MemoryGuard(env={}, torch_loader=lambda: None),
    )
    assert svc.device == "cpu"
    assert svc.tts_engine.device == "cpu"  # MeloTTS KR
    assert svc.openvoice.device == "cpu"  # OpenVoice V2
    assert svc.stt.whisper.device == "cpu"  # faster-whisper
    assert svc.stt.whisper.compute_type == "int8"
    assert svc.health()["device"] == "cpu"
    assert svc.health()["engines"]["tts"]["device"] == "cpu"


# ── REST: /synthesize ────────────────────────────────────────────────────────


def test_rest_synthesize_returns_audio_profile_and_zero_cost(tmp_path):
    tts = FakeTts()
    svc = _service(tmp_path, tts=tts)
    with TestClient(create_gradio_api_app(svc)) as c:
        r = c.post(
            "/synthesize",
            json={"text": "안녕하세요, 떼돈이에요.", "profile": "warm", "openvoice": "false"},
        )
        assert r.status_code == 200, r.text
        assert r.headers["x-request-id"].startswith("vg-")
        body = r.json()
        assert base64.b64decode(body["audio_base64"]).startswith(b"RIFF")
        assert body["engine"] == "melotts" and body["content_type"] == "audio/wav"
        assert body["provider"] == "voice_server_gradio" and body["transport"] == "hf-gradio-free"
        assert body["cost"] == {"krw": 0, "paid_api_used": False}
        assert body["voice_profile"]["key"] == "warm"
        assert body["fallback_chain"] == ["melotts", "browser_tts", "text"]
        assert tts.calls[0]["speed"] == 0.95  # warm speed 0.95
        assert body["openvoice"]["applied"] is False and body["openvoice"]["mode"] == "false"


@pytest.mark.parametrize(
    ("payload", "expected_speed"),
    [
        ({"text": "문장", "emotion": "reassuring"}, 0.95),
        ({"text": "문장", "style": "careful"}, 1.08),
        ({"text": "문장", "profile": "thinking", "speed": 1.2}, 1.2),
    ],
)
def test_rest_synthesize_resolves_aliases_and_overrides(tmp_path, payload, expected_speed):
    tts = FakeTts()
    svc = _service(tmp_path, tts=tts)
    with TestClient(create_gradio_api_app(svc)) as c:
        r = c.post("/synthesize", json=payload)
        assert r.status_code == 200, r.text
        assert tts.calls[0]["speed"] == expected_speed


def test_rest_synthesize_validation_errors(tmp_path):
    svc = _service(tmp_path, max_text_chars=10)
    with TestClient(create_gradio_api_app(svc)) as c:
        assert c.post("/synthesize", json={"text": ""}).status_code == 422
        r = c.post("/synthesize", json={"text": "가" * 11})
        assert r.status_code == 422 and r.json()["error"] == "text_too_long"
        r2 = c.post("/synthesize", json={"text": "문장", "profile": "nope"})
        assert r2.status_code == 422 and r2.json()["error"] == "unknown_profile"
        r3 = c.post("/synthesize", json={"text": "문장", "unexpected": 1})
        assert r3.status_code == 422 and r3.json()["error"] == "validation_error"


# ── REST: /transcribe ────────────────────────────────────────────────────────


def test_rest_transcribe_speech_and_silence_skip(tmp_path):
    silent = FakeStt(
        vad={"checked": True, "speech": False, "reason": "no_speech", "backend": "silero_vad"}
    )
    svc = _service(tmp_path, stt=silent)
    with TestClient(create_gradio_api_app(svc)) as c:
        r = c.post("/transcribe", files={"file": ("v.wav", silence_wav(0.6), "audio/wav")})
        assert r.status_code == 200
        body = r.json()
        assert body["skipped_stt"] is True and body["transcript"] == ""
        assert body["provider"] == "voice_server_gradio" and body["cost"]["krw"] == 0
        assert silent.transcribe_calls == []  # 무음이면 whisper 미호출

    stt = FakeStt()
    svc2 = _service(tmp_path / "speech", stt=stt)
    with TestClient(create_gradio_api_app(svc2)) as c:
        r = c.post(
            "/transcribe",
            files={"file": ("v.wav", speech_wav(0.6), "audio/wav")},
            data={"language": "ko"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["transcript"] == "안녕하세요 떼돈이에요"
        assert body["transport"] == "hf-gradio-free" and body["cost"] == {
            "krw": 0,
            "paid_api_used": False,
        }
        assert stt.transcribe_calls == [{"size": len(speech_wav(0.6)), "language": "ko"}]


def test_rest_transcribe_rejects_empty_and_oversized(tmp_path):
    svc = _service(tmp_path, max_audio_bytes=100)
    with TestClient(create_gradio_api_app(svc)) as c:
        r = c.post("/transcribe", files={"file": ("v.wav", b"", "audio/wav")})
        assert r.status_code == 422 and r.json()["error"] == "empty_audio"
        r2 = c.post("/transcribe", files={"file": ("v.wav", speech_wav(0.3), "audio/wav")})
        assert r2.status_code == 413 and r2.json()["error"] == "audio_too_large"


# ── 토큰 · 동시성 · 타임아웃 ─────────────────────────────────────────────────


def test_optional_bearer_token_protects_audio_but_not_health(tmp_path):
    svc = _service(tmp_path, token="s3cret")
    with TestClient(create_gradio_api_app(svc)) as c:
        assert c.get("/health").status_code == 200  # 상태는 토큰 없이도 열림
        r = c.post("/synthesize", json={"text": "안녕"})
        assert r.status_code == 401 and r.json()["error"] == "unauthorized"
        assert r.headers["www-authenticate"] == "Bearer"
        r2 = c.post("/synthesize", json={"text": "안녕"}, headers={"Authorization": "Bearer wrong"})
        assert r2.status_code == 401
        r3 = c.post(
            "/synthesize", json={"text": "안녕"}, headers={"Authorization": "Bearer s3cret"}
        )
        assert r3.status_code == 200 and "s3cret" not in r3.text
        r4 = c.post("/transcribe", files={"file": ("v.wav", speech_wav(0.3), "audio/wav")})
        assert r4.status_code == 401 and r4.json()["error"] == "unauthorized"


def test_queue_full_returns_429_while_one_request_runs(tmp_path):
    enter, release = threading.Event(), threading.Event()
    tts = FakeTts(enter_event=enter, release_event=release)
    svc = _service(tmp_path, tts=tts, max_concurrency=1, max_queue=0, queue_timeout_s=0.5)
    first: dict = {}

    def run_first() -> None:
        first["out"] = svc.synthesize(SynthesizeRequest(text="첫 번째 문장"))

    thread = threading.Thread(target=run_first)
    thread.start()
    assert enter.wait(3)
    with pytest.raises(VoiceServerError) as err:
        svc.synthesize(SynthesizeRequest(text="두 번째 문장"))
    assert err.value.code == "voice_server_busy" and err.value.status_code == 429
    assert err.value.retry_after_s == 2
    release.set()
    thread.join(timeout=3)
    assert first["out"]["engine"] == "melotts"
    assert svc.gate.snapshot()["in_flight"] == 0


def test_queue_wait_timeout_returns_503(tmp_path):
    enter, release = threading.Event(), threading.Event()
    tts = FakeTts(enter_event=enter, release_event=release)
    svc = _service(tmp_path, tts=tts, max_concurrency=1, max_queue=1, queue_timeout_s=0.05)
    thread = threading.Thread(target=lambda: svc.synthesize(SynthesizeRequest(text="첫 번째")))
    thread.start()
    assert enter.wait(3)
    with pytest.raises(VoiceServerError) as err:
        svc.synthesize(SynthesizeRequest(text="둘째"))
    assert err.value.code == "voice_server_queue_timeout" and err.value.status_code == 503
    release.set()
    thread.join(timeout=3)


def test_request_timeout_returns_504_and_releases_slot(tmp_path):
    tts = FakeTts(delay_s=0.3)
    svc = _service(tmp_path, tts=tts, request_timeout_s=0.05, queue_timeout_s=1.0, max_queue=0)
    with pytest.raises(VoiceServerError) as err:
        svc.synthesize(SynthesizeRequest(text="느린 문장"))
    assert err.value.code == "voice_server_timeout" and err.value.status_code == 504
    assert svc.gate.snapshot()["in_flight"] == 0  # 응답은 바로, 슬롯은 풀림
    time.sleep(0.35)
    tts.delay_s = 0.0
    out = svc.synthesize(SynthesizeRequest(text="이제 빠른 문장"))
    assert out["engine"] == "melotts"


def test_thread_gate_limits_concurrency_and_reports_snapshot():
    gate = ThreadGate(1, 0)
    gate.acquire(0.5, stage="tts")
    assert gate.snapshot()["in_flight"] == 1 and gate.snapshot()["max_concurrency"] == 1
    with pytest.raises(VoiceServerError) as err:
        gate.acquire(0.1, stage="tts")
    assert err.value.code == "voice_server_busy"
    gate.release()
    assert gate.snapshot()["in_flight"] == 0
    gate.acquire(0.1)
    gate.release()


# ── OpenVoice 동의 게이트 재사용 · 기준 음성 등록 ────────────────────────────


def test_openvoice_uses_existing_consent_gate_and_falls_back_honestly(tmp_path):
    tts, ov = FakeTts(), FakeOpenVoice()
    svc = _service(tmp_path, tts=tts, openvoice=ov, openvoice_timeout_s=0.5)
    client = TestClient(create_gradio_api_app(svc))
    # 기준 음성 없이 → MeloTTS 원본(정직 표시)
    out = svc.synthesize(SynthesizeRequest(text="안녕하세요"))
    assert out["engine"] == "melotts" and out["openvoice"]["applied"] is False
    assert out["openvoice"]["reason"] == "no_reference_voice"

    # 동의 메타 없이 등록 → 422 consent_required (기존 voices 규칙 그대로)
    form = {"voice_id": "ttedon", "consent_confirmed": "false"}
    r = client.post(
        "/voices/reference",
        data=form,
        files={"file": ("ref.wav", speech_wav(1.0), "audio/wav")},
    )
    assert r.status_code == 422 and r.json()["error"] == "consent_required"
    assert "consent_confirmed" in r.json()["missing"]

    # 동의·권한 4개 모두 → 201 등록
    ok = _register_reference(client, voice_id="ttedon")
    assert ok.status_code == 201, ok.text
    assert ok.json()["stored"] is True and ok.json()["consent_confirmed"] is True
    listed = client.get("/voices").json()
    assert listed["count"] == 1 and listed["voices"][0]["voice_id"] == "ttedon"

    # 등록 후 → MeloTTS + OpenVoice V2 톤 변환
    out2 = svc.synthesize(SynthesizeRequest(text="안녕하세요"))
    assert out2["engine"] == "melotts+openvoice" and out2["openvoice"]["applied"] is True
    assert len(ov.calls) == 1 and ov.calls[0]["ref"] == len(speech_wav(1.0))


def test_reference_registration_route_also_requires_token_when_set(tmp_path):
    svc = _service(tmp_path, token="t0k")
    client = TestClient(create_gradio_api_app(svc))
    r = _register_reference(client, voice_id="ttedon")
    assert r.status_code == 401


# ── edge-tts 선택 0원 폴백 ───────────────────────────────────────────────────


class _FakeCommunicate:
    def __init__(self, chunks: list[dict], fail: bool = False) -> None:
        self.chunks = chunks
        self.fail = fail

    async def stream(self):
        for chunk in self.chunks:
            if self.fail:
                raise RuntimeError("network down")
            yield chunk


def _edge_factory(chunks: list[dict], *, fail: bool = False):
    calls: dict = {}

    def factory(text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz"):
        calls.update(text=text, voice=voice, rate=rate, pitch=pitch)
        return _FakeCommunicate(chunks, fail=fail)

    return factory, calls


MP3_CHUNKS = [
    {"type": "audio", "data": b"ID3"},
    {"type": "WordBoundary", "offset": 0},
    {"type": "audio", "data": b"\xff\xfb\x90\x00" * 20},
]


def test_edge_tts_rate_pitch_helpers():
    assert rate_from_speed(1.0) == "+0%"
    assert rate_from_speed(1.08) == "+8%"
    assert rate_from_speed(0.95) == "-5%"
    assert rate_from_speed(0.1) == "-50%" and rate_from_speed(5.0) == "+100%"
    assert rate_from_speed(None) == "+0%"
    assert pitch_from_hint(0.04) == "+4Hz" and pitch_from_hint(-0.02) == "-2Hz"
    assert pitch_from_hint(None) == "+0Hz"


def test_edge_tts_engine_streams_audio_and_maps_profile_voice():
    factory, calls = _edge_factory(MP3_CHUNKS)
    engine = EdgeTTSEngine(communicate_factory=factory)
    out = engine.synthesize("안녕하세요, 떼돈이에요.", speed=1.08, pitch=0.04, profile="urgent")
    assert out["audio"] == b"ID3" + b"\xff\xfb\x90\x00" * 20
    assert out["content_type"] == "audio/mpeg" and out["sample_rate"] == 24000
    assert out["voice"] == PROFILE_VOICES["urgent"] == "ko-KR-SunHiNeural"
    assert (out["rate"], out["pitch"]) == ("+8%", "+4Hz")
    assert calls["text"] == "안녕하세요, 떼돈이에요." and calls["voice"] == "ko-KR-SunHiNeural"
    thinking, _ = _edge_factory(MP3_CHUNKS)
    out2 = EdgeTTSEngine(communicate_factory=thinking).synthesize("문장", profile="thinking")
    assert out2["voice"] == "ko-KR-InJoonNeural"
    status = engine.status()
    assert status["unofficial"] is True and status["network_required"] is True
    assert status["cost_krw"] == 0 and status["note"] == EDGE_FALLBACK_NOTE


def test_edge_tts_errors_are_honest_engine_errors(monkeypatch):
    factory, _ = _edge_factory(MP3_CHUNKS)
    engine = EdgeTTSEngine(communicate_factory=factory)
    with pytest.raises(EngineError) as e:
        engine.synthesize("   ")
    assert e.value.code == "empty_text" and e.value.status_code == 422

    failing, _ = _edge_factory(MP3_CHUNKS, fail=True)
    with pytest.raises(EngineError) as e2:
        EdgeTTSEngine(communicate_factory=failing).synthesize("문장")
    assert e2.value.code == "tts_failed" and e2.value.status_code == 502
    assert e2.value.extra.get("unofficial") is True

    monkeypatch.setattr(EdgeTTSEngine, "installed", staticmethod(lambda: False))
    with pytest.raises(EngineError) as e3:
        EdgeTTSEngine().synthesize("문장")
    assert e3.value.code == "tts_unavailable" and e3.value.status_code == 503


def test_edge_tts_fallback_used_only_when_enabled_and_melotts_fails(tmp_path):
    broken = FakeTts(
        error=EngineError(
            "tts_unavailable", "MeloTTS가 설치되어 있지 않아요", status_code=503, stage="tts"
        )
    )
    fake_edge = EdgeTTSEngine(communicate_factory=_edge_factory(MP3_CHUNKS)[0])
    svc = _service(tmp_path, tts=broken, edge_tts=fake_edge, edge_tts_fallback=True)
    out = svc.synthesize(SynthesizeRequest(text="안녕하세요", profile="warm"))
    assert out["engine"] == "edge-tts" and out["content_type"] == "audio/mpeg"
    assert out["warning"] == "melotts_fallback:edge_tts (tts_unavailable)"
    assert out["cost"] == {"krw": 0, "paid_api_used": False}
    assert out["fallback_chain"] == ["edge_tts", "browser_tts", "text"]
    assert out["edge_tts"]["unofficial"] is True and out["edge_tts"]["voice"] == "ko-KR-SunHiNeural"
    assert out["duration_estimated"] is True and out["duration_s"] > 0
    assert out["steps"][0] == {"step": "melotts", "ok": False, "reason": "tts_unavailable"}
    assert out["steps"][1]["ok"] is True and out["steps"][1]["step"] == "edge-tts"
    assert base64.b64decode(out["audio_base64"]).startswith(b"ID3")
    health = svc.health()
    assert health["status"] == "degraded"  # MeloTTS 실패는 숨기지 않는다
    assert health["cold_start"]["models"]["tts"]["error"]["code"] == "tts_unavailable"
    assert health["edge_tts_fallback"]["enabled"] is True


def test_without_edge_fallback_melotts_failure_is_503_with_browser_chain(tmp_path):
    broken = FakeTts(
        error=EngineError(
            "tts_unavailable", "MeloTTS가 설치되어 있지 않아요", status_code=503, stage="tts"
        )
    )
    fake_edge = EdgeTTSEngine(communicate_factory=_edge_factory(MP3_CHUNKS)[0])
    svc = _service(tmp_path, tts=broken, edge_tts=fake_edge, edge_tts_fallback=False)
    assert svc.health()["edge_tts_fallback"]["enabled"] is False
    with TestClient(create_gradio_api_app(svc)) as c:
        r = c.post("/synthesize", json={"text": "안녕하세요"})
        assert r.status_code == 503
        body = r.json()
        assert body["error"] == "tts_unavailable"
        assert body["fallback_chain"] == ["browser_tts", "text"]
        assert "edge-tts" not in json.dumps(body)


def test_edge_tts_fallback_does_not_replace_explicit_non_tts_errors(tmp_path):
    broken = FakeTts(
        error=EngineError("voice_conversion_failed", "x", status_code=500, stage="voice_conversion")
    )
    fake_edge = EdgeTTSEngine(communicate_factory=_edge_factory(MP3_CHUNKS)[0])
    svc = _service(tmp_path, tts=broken, edge_tts=fake_edge, edge_tts_fallback=True)
    with pytest.raises(VoiceServerError) as err:
        svc.synthesize(SynthesizeRequest(text="안녕하세요"))
    assert err.value.code == "voice_conversion_failed"


# ── create_gradio_app: gradio 없이도 REST는 만든다 ───────────────────────────


def test_create_gradio_app_without_ui_works_and_mount_ui_requires_gradio(tmp_path, monkeypatch):
    app = create_gradio_app(
        make_config(tmp_path),
        stt=FakeStt(),
        tts=FakeTts(),
        openvoice=FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        guard=MemoryGuard(env={}, torch_loader=lambda: None),
        mount_ui=False,
    )
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        feed = app.openapi()["paths"]
        assert "/synthesize" in feed and "/transcribe" in feed and "/health" in feed

    import builtins

    real_import = builtins.__import__

    def no_gradio(name, *a, **k):
        if name == "gradio" or name.startswith("gradio."):
            raise ImportError("No module named 'gradio'")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_gradio)
    with pytest.raises(GradioUnavailable):
        create_gradio_app(make_config(tmp_path / "x"), stt=FakeStt(), tts=FakeTts(), mount_ui=True)


# ── RemoteVoiceProvider: gradio · gradio_call 모드 ───────────────────────────


@pytest.mark.parametrize(
    ("base_url", "api_mode", "expected"),
    [
        ("https://me-ttedon-voice.hf.space", "auto", "gradio"),
        ("https://me-ttedon-voice.hf.space/", "auto", "gradio"),
        ("https://voice.example", "auto", "fastapi"),
        ("http://127.0.0.1:7860", "auto", "fastapi"),
        ("https://me-ttedon-voice.hf.space", "fastapi", "fastapi"),
        ("https://voice.example", "gradio", "gradio"),
        ("https://voice.example", "gradio_call", "gradio_call"),
    ],
)
def test_remote_api_mode_resolution(base_url, api_mode, expected):
    assert RemoteVoiceProvider(base_url, api_mode=api_mode).resolved_mode() == expected


def test_api_mode_helpers_normalize_and_detect():
    assert normalize_api_mode("gradio-api") == "gradio_call"
    assert normalize_api_mode("gradio_rest") == "gradio"
    assert normalize_api_mode("v1") == "fastapi"
    assert normalize_api_mode("bogus") == "auto" and normalize_api_mode(None) == "auto"
    assert detect_api_mode("https://someone-ttedon-voice.hf.space") == "gradio"
    assert detect_api_mode("https://voice.example") == "fastapi"


def test_remote_gradio_mode_posts_to_free_space_rest_routes():
    rec = ScriptedOpener(
        [
            _json_response(_synth_body()),
            _json_response(
                {
                    "transcript": "이용권 기한이 사흘 남았어요",
                    "duration_s": 1.1,
                    "language": "ko",
                    "skipped_stt": False,
                }
            ),
        ]
    )
    p = RemoteVoiceProvider(
        "https://me-ttedon-voice.hf.space/", token="tok", api_mode="gradio", opener=rec
    )
    res = p.synthesize("안녕하세요, 떼돈이에요.", instructions=STYLES["relief"])
    assert res.audio == AUDIO and res.content_type == "audio/wav" and res.duration_s == 0.4
    post = rec.requests[0]
    assert post["url"] == "https://me-ttedon-voice.hf.space/synthesize"
    assert post["headers"]["authorization"] == "Bearer tok"
    assert "tok" not in post["url"]
    sent = json.loads(post["data"].decode("utf-8"))
    assert sent["text"] == "안녕하세요, 떼돈이에요." and sent["profile"] == "warm"

    tr = p.transcribe(speech_wav(0.5), "audio/wav", "voice.wav", language="ko")
    assert tr.transcript == "이용권 기한이 사흘 남았어요" and tr.provider == "remote"
    tr_req = rec.requests[1]
    assert tr_req["url"] == "https://me-ttedon-voice.hf.space/transcribe"
    assert tr_req["headers"]["content-type"].startswith("multipart/form-data; boundary=")
    assert speech_wav(0.5)[:40] in tr_req["data"] and b"\r\nko\r\n" in tr_req["data"]
    assert [r["url"] for r in rec.requests] == [
        "https://me-ttedon-voice.hf.space/synthesize",
        "https://me-ttedon-voice.hf.space/transcribe",
    ]
    assert not any("api.openai.com" in r["url"] or "/v1/" in r["url"] for r in rec.requests)


def test_remote_gradio_call_mode_uses_gradio_api_call_with_sse():
    synth_json = json.dumps(_synth_body(), ensure_ascii=False)
    sse = (
        "event: generating\ndata: null\n\n"
        "event: heartbeat\n\n"
        f"event: complete\ndata: {json.dumps([synth_json], ensure_ascii=False)}\n\n"
    ).encode()
    rec = ScriptedOpener(
        [
            _json_response({"event_id": "evt-1"}),
            FakeResponse(lines=sse.splitlines(keepends=True)),
        ]
    )
    p = RemoteVoiceProvider(
        "https://me-x.hf.space", token="t0k", api_mode="gradio_call", opener=rec
    )
    res = p.synthesize("안녕하세요", profile="warm")
    assert res.audio == AUDIO and res.duration_s == 0.4 and res.warning is None
    post, get = rec.requests
    assert post["url"] == "https://me-x.hf.space/gradio_api/call/synthesize"
    assert post["method"] == "POST" and post["headers"]["authorization"] == "Bearer t0k"
    assert json.loads(post["data"].decode("utf-8")) == {"data": ["안녕하세요", "warm", "auto", ""]}
    assert get["url"] == "https://me-x.hf.space/gradio_api/call/synthesize/evt-1"
    assert get["method"] == "GET"
    assert get["headers"]["accept"] == "text/event-stream"
    assert get["headers"]["authorization"] == "Bearer t0k"


def test_remote_gradio_call_transcribe_sends_base64_and_reads_json_result():
    tr = {
        "transcript": "세일 상품권 남은 횟수 알려 줘",
        "duration_s": 0.9,
        "language": "ko",
        "skipped_stt": False,
        "warning": None,
    }
    sse = (
        "event: complete\ndata: "
        + json.dumps([json.dumps(tr, ensure_ascii=False)], ensure_ascii=False)
        + "\n\n"
    ).encode()
    rec = ScriptedOpener(
        [_json_response({"event_id": "e2"}), FakeResponse(lines=sse.splitlines(keepends=True))]
    )
    p = RemoteVoiceProvider("https://me-x.hf.space", api_mode="gradio_call", opener=rec)
    res = p.transcribe(speech_wav(0.4), "audio/wav", "a.wav", language="ko")
    assert res.transcript == "세일 상품권 남은 횟수 알려 줘" and res.duration_s == 0.9
    post = rec.requests[0]
    assert post["url"] == "https://me-x.hf.space/gradio_api/call/transcribe"
    data = json.loads(post["data"].decode("utf-8"))["data"]
    assert len(data) == 2 and base64.b64decode(data[0]) == speech_wav(0.4) and data[1] == "ko"


def test_remote_gradio_call_error_events_and_server_error_payloads():
    # SSE event: error
    rec = ScriptedOpener(
        [
            _json_response({"event_id": "e1"}),
            FakeResponse(lines=[b"event: error\n", b'data: {"detail":"boom"}\n', b"\n"]),
        ]
    )
    p = RemoteVoiceProvider("https://me-x.hf.space", api_mode="gradio_call", opener=rec)
    with pytest.raises(RemoteVoiceProviderError) as e:
        p.synthesize("안녕")
    assert e.value.code == "tts_failed" and e.value.cause == "voice_server_gradio:error"

    # 끝까지 complete 없음
    rec2 = ScriptedOpener(
        [_json_response({"event_id": "e2"}), FakeResponse(lines=[b"event: heartbeat\n", b"\n"])]
    )
    with pytest.raises(RemoteVoiceProviderError) as e2:
        RemoteVoiceProvider(
            "https://me-x.hf.space", api_mode="gradio_call", opener=rec2
        ).synthesize("안녕")
    assert e2.value.cause == "voice_server_gradio_no_complete"

    # complete 안에 오류 JSON (콜드스타트 등)
    err_json = json.dumps({"error": "warming_up", "detail": "곧 준비돼요"})
    sse = f"event: complete\ndata: {json.dumps([err_json])}\n\n".encode()
    rec3 = ScriptedOpener(
        [_json_response({"event_id": "e3"}), FakeResponse(lines=sse.splitlines(keepends=True))]
    )
    with pytest.raises(RemoteVoiceProviderError) as e3:
        RemoteVoiceProvider(
            "https://me-x.hf.space", api_mode="gradio_call", opener=rec3
        ).synthesize("안녕")
    assert e3.value.cause == "voice_server_remote:warming_up"
    assert e3.value.remote_error == "warming_up" and "곧 준비돼요" in e3.value.detail

    # POST 단계에서 오류 JSON
    rec4 = ScriptedOpener([_json_response({"error": "unauthorized", "detail": "토큰"})])
    with pytest.raises(RemoteVoiceProviderError) as e4:
        RemoteVoiceProvider(
            "https://me-x.hf.space", api_mode="gradio_call", opener=rec4
        ).synthesize("안녕")
    assert e4.value.cause == "voice_server_remote:unauthorized"


def test_remote_gradio_mode_surfaces_server_error_json_as_provider_error():
    rec = ScriptedOpener(
        [
            _json_response(
                {"error": "voice_server_busy", "detail": "다른 요청 처리 중", "retry_after_s": 2}
            )
        ]
    )
    p = RemoteVoiceProvider("https://me-x.hf.space", api_mode="gradio", opener=rec)
    with pytest.raises(RemoteVoiceProviderError) as e:
        p.synthesize("안녕")
    assert e.value.code == "tts_failed" and e.value.cause == "voice_server_remote:voice_server_busy"
    assert e.value.remote_error == "voice_server_busy"
    assert all(r["url"].startswith("https://me-x.hf.space/synthesize") for r in rec.requests)
    assert not any("api.openai.com" in r["url"] for r in rec.requests)


def test_remote_health_reads_gradio_health_and_fastapi_warming_503():
    rec = ScriptedOpener(
        [
            _json_response(
                {
                    "status": "cold_start",
                    "idle_sleep": {"free_hardware_sleep_hours": 48},
                    "free": {"paid_apis": []},
                }
            )
        ]
    )
    p = RemoteVoiceProvider("https://me-x.hf.space", api_mode="gradio", opener=rec)
    h = p.health()
    assert h["status"] == "cold_start" and h["http_status"] == 200 and h["mode"] == "gradio"
    assert rec.requests[0]["url"] == "https://me-x.hf.space/health"
    assert rec.requests[0]["method"] == "GET"

    err = urllib.error.HTTPError(
        "https://voice.example/health/ready",
        503,
        "err",
        hdrs=None,
        fp=io.BytesIO(b'{"status":"warming_up","cold_start":{"warming":true}}'),
    )
    rec2 = ScriptedOpener([err])
    h2 = RemoteVoiceProvider("https://voice.example", opener=rec2).health()
    assert h2["status"] == "warming_up" and h2["http_status"] == 503 and h2["mode"] == "fastapi"
    assert rec2.requests[0]["url"] == "https://voice.example/health/ready"


def test_remote_stream_gradio_mode_emits_single_real_chunk_and_error():
    rec = ScriptedOpener([_json_response(_synth_body())])
    p = RemoteVoiceProvider("https://me-x.hf.space", api_mode="gradio", opener=rec)
    events = list(p.stream_synthesize("문장 하나. 문장 둘.", profile="warm"))
    assert [e["type"] for e in events] == ["meta", "audio_chunk", "done"]
    assert events[0]["chunks"] == 1 and events[0]["mode"] == "gradio"
    assert events[1]["audio_base64"] == base64.b64encode(AUDIO).decode("ascii")
    assert events[1]["index"] == 0 and events[1]["text"] == "문장 하나. 문장 둘."
    assert events[2]["audio_chunks"] == 1
    assert rec.requests[0]["url"] == "https://me-x.hf.space/synthesize"

    rec2 = ScriptedOpener([urllib.error.URLError("down")])
    events2 = list(
        RemoteVoiceProvider(
            "https://me-x.hf.space", api_mode="gradio", opener=rec2
        ).stream_synthesize("문장")
    )
    assert [e["type"] for e in events2] == ["meta", "error"]
    assert events2[1]["error"] == "tts_failed"


def test_make_voice_provider_passes_voice_server_api_and_never_constructs_openai(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError("auto+VOICE_SERVER_URL must never construct OpenAIVoiceProvider")

    monkeypatch.setattr(vp, "OpenAIVoiceProvider", _boom)
    monkeypatch.setattr(vp, "_local_available", lambda: False)
    p = make_voice_provider(
        _settings(
            voice_provider="auto",
            openai_api_key="sk-test-key",
            voice_server_url="https://me-ttedon-voice.hf.space",
            voice_server_api="gradio_call",
        )
    )
    assert isinstance(p, FallbackChainProvider) and p.chain == ["remote", "stub"]
    primary = p.providers[0][1]
    assert isinstance(primary, RemoteVoiceProvider)
    assert primary.api_mode == "gradio_call" and primary.resolved_mode() == "gradio_call"

    auto = make_voice_provider(
        _settings(voice_server_url="https://me-ttedon-voice.hf.space", voice_server_api="auto")
    )
    assert auto.providers[0][1].resolved_mode() == "gradio"
    assert _settings().voice_server_api == "auto"


def test_free_voice_modules_never_touch_paid_openai_endpoints_or_keys():
    for rel in (
        "voice_server/gradio_app.py",
        "voice_server/engines/edge_tts.py",
        "backend/app/voice/remote_provider.py",
    ):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "api.openai.com" not in text, rel
        assert "OPENAI_API_KEY" not in text, rel
    src = (REPO_ROOT / "voice_server/gradio_app.py").read_text(encoding="utf-8")
    assert "paid_apis" in src and '"cost_krw": 0' in src
    assert "hf_pro_required" in src
