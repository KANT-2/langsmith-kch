"""voice_server 운영 안정 장치 · 기준 음성(동의 게이트) 계약.

- Bearer 토큰 인증(VOICE_SERVER_TOKEN) · 토큰 비었을 때 개발 모드
- 동시 요청 제한(asyncio.Semaphore) → 대기열 초과 429 · 대기 시간 초과 503 · 요청 타임아웃 504
- 요청 ID 헤더 · 구조화 JSON 로그(토큰·본문 없음)
- /v1/voices/reference: 동의·권한(consent_confirmed·owner·license·purpose) 누락 422 거부 ·
  경로 이동 voice_id 거부 · WAV 검증 · 원자 저장(0600) · sha256 변조 감지
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import threading

import pytest
from fastapi.testclient import TestClient
from voice_server.app import create_app
from voice_server.errors import GateBusy, GateTimeout
from voice_server.limits import ConcurrencyGate
from voice_server.logging_utils import JsonFormatter
from voice_server.voices import ReferenceVoiceStore

from tests._voice_server_helpers import (
    FakeOpenVoice,
    FakeStt,
    FakeTts,
    make_config,
    register_reference,
    speech_wav,
)

TOKEN = "voice-server-secret-token"


def _app(tmp_path, *, stt=None, tts=None, openvoice=None, **cfg_kw):
    cfg = make_config(tmp_path, **cfg_kw)
    return create_app(
        cfg,
        stt=stt or FakeStt(),
        tts=tts or FakeTts(),
        openvoice=openvoice or FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        mutate_env=False,
        run_preload=False,
    )


def _auth(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ── 인증 ─────────────────────────────────────────────────────────────────────


def test_bearer_token_required_for_v1_and_health_stays_open(tmp_path):
    app = _app(tmp_path, token=TOKEN)
    with TestClient(app) as c:
        assert c.get("/health/live").status_code == 200
        ready = c.get("/health/ready")
        assert ready.status_code == 200 and ready.json()["auth_enabled"] is True

        for method, path, kw in (
            ("post", "/v1/synthesize", {"json": {"text": "안녕"}}),
            ("post", "/v1/synthesize/stream", {"json": {"text": "안녕"}}),
            ("get", "/v1/voices", {}),
        ):
            r = getattr(c, method)(path, **kw)
            assert r.status_code == 401, path
            body = r.json()
            assert body["error"] == "unauthorized" and body["request_id"]
            assert r.headers.get("www-authenticate") == "Bearer"

        wrong = c.post("/v1/synthesize", json={"text": "안녕"}, headers=_auth("wrong"))
        assert wrong.status_code == 401
        basic = c.post(
            "/v1/synthesize", json={"text": "안녕"}, headers={"Authorization": f"Basic {TOKEN}"}
        )
        assert basic.status_code == 401

        ok = c.post("/v1/synthesize", json={"text": "안녕"}, headers=_auth())
        assert ok.status_code == 200, ok.text
        assert c.get("/v1/voices", headers=_auth()).status_code == 200


def test_v1_transcribe_and_reference_also_require_token(tmp_path):
    app = _app(tmp_path, token=TOKEN)
    with TestClient(app) as c:
        r = c.post("/v1/transcribe", files={"file": ("a.wav", speech_wav(0.4), "audio/wav")})
        assert r.status_code == 401
        ref = register_reference(c)
        assert ref.status_code == 401
        assert list((tmp_path / "refs").glob("*")) == []  # 거절 전엔 아무것도 저장하지 않는다


def test_empty_token_is_dev_mode_and_reported_honestly(tmp_path):
    app = _app(tmp_path, token="")
    with TestClient(app) as c:
        assert c.get("/health/ready").json()["auth_enabled"] is False
        assert c.post("/v1/synthesize", json={"text": "안녕"}).status_code == 200


# ── 동시성 · 대기열 · 타임아웃 ────────────────────────────────────────────────


def test_concurrency_gate_limits_queue_then_429_and_times_out():
    async def scenario():
        gate = ConcurrencyGate(max_concurrency=1, max_queue=1)
        await gate.acquire(1.0, stage="tts")
        entered = asyncio.Event()

        async def waiter():
            entered.set()
            await gate.acquire(1.0)
            gate.release()

        task = asyncio.create_task(waiter())
        await entered.wait()
        await asyncio.sleep(0.02)
        snap = gate.snapshot()
        assert snap == {"max_concurrency": 1, "max_queue": 1, "in_flight": 1, "waiting": 1}

        with pytest.raises(GateBusy) as busy:
            await gate.acquire(1.0)
        assert busy.value.status_code == 429 and busy.value.code == "voice_server_busy"
        assert busy.value.retry_after_s == 2

        gate.release()
        await task
        assert gate.snapshot()["in_flight"] == 0 and gate.snapshot()["waiting"] == 0

        await gate.acquire(1.0)
        with pytest.raises(GateTimeout) as timed:
            await gate.acquire(0.05, stage="stt")
        assert timed.value.status_code == 503 and timed.value.code == "voice_server_queue_timeout"
        assert timed.value.fallback_chain == ["browser_stt", "text"]
        gate.release()
        assert gate.snapshot()["in_flight"] == 0

    asyncio.run(scenario())


def test_synthesize_returns_429_when_queue_is_full_while_one_request_runs(tmp_path):
    enter, release = threading.Event(), threading.Event()
    tts = FakeTts(enter_event=enter, release_event=release)
    app = _app(tmp_path, tts=tts, max_concurrency=1, max_queue=0, queue_timeout_s=0.1)
    with TestClient(app) as c:
        result: dict = {}

        def first_request():
            result["r"] = c.post("/v1/synthesize", json={"text": "첫 요청"})

        th = threading.Thread(target=first_request)
        th.start()
        assert enter.wait(timeout=3)

        busy = c.post("/v1/synthesize", json={"text": "둘째 요청"})
        assert busy.status_code == 429
        body = busy.json()
        assert body["error"] == "voice_server_busy"
        assert body["fallback_chain"] == ["browser_tts", "text"]
        assert busy.headers.get("retry-after") == "2"

        release.set()
        th.join(timeout=5)
        assert result["r"].status_code == 200
        assert app.state.gate.snapshot()["in_flight"] == 0


def test_synthesize_queue_wait_timeout_is_503(tmp_path):
    enter, release = threading.Event(), threading.Event()
    tts = FakeTts(enter_event=enter, release_event=release)
    app = _app(tmp_path, tts=tts, max_concurrency=1, max_queue=2, queue_timeout_s=0.05)
    with TestClient(app) as c:
        result: dict = {}
        th = threading.Thread(
            target=lambda: result.setdefault(
                "r", c.post("/v1/synthesize", json={"text": "첫 요청"})
            )
        )
        th.start()
        assert enter.wait(timeout=3)

        waiting = c.post("/v1/synthesize", json={"text": "둘째 요청"})
        assert waiting.status_code == 503
        assert waiting.json()["error"] == "voice_server_queue_timeout"
        assert waiting.headers.get("retry-after") == "5"

        release.set()
        th.join(timeout=5)
        assert result["r"].status_code == 200


def test_request_timeout_is_504_and_releases_slot(tmp_path):
    tts = FakeTts(delay_s=0.3)
    app = _app(tmp_path, tts=tts, request_timeout_s=0.05)
    with TestClient(app) as c:
        r = c.post("/v1/synthesize", json={"text": "느린 합성"})
        assert r.status_code == 504
        body = r.json()
        assert body["error"] == "voice_server_timeout"
        assert body["fallback_chain"] == ["browser_tts", "text"]
        # 첫 요청의 스레드가 끝난 뒤, 슬롯이 풀렸는지 정상 요청으로 확인한다
        import time

        tts.delay_s = 0.0
        time.sleep(0.35)
        again = c.post("/v1/synthesize", json={"text": "다음 요청"})
        assert again.status_code == 200, again.text


def test_stream_rejects_with_429_when_busy_before_starting_response(tmp_path):
    enter, release = threading.Event(), threading.Event()
    tts = FakeTts(enter_event=enter, release_event=release)
    app = _app(tmp_path, tts=tts, max_concurrency=1, max_queue=0, queue_timeout_s=0.1)
    with TestClient(app) as c:
        result: dict = {}
        th = threading.Thread(
            target=lambda: result.setdefault(
                "r", c.post("/v1/synthesize", json={"text": "첫 요청"})
            )
        )
        th.start()
        assert enter.wait(timeout=3)
        stream = c.post("/v1/synthesize/stream", json={"text": "스트림 요청"})
        assert stream.status_code == 429
        assert stream.json()["error"] == "voice_server_busy"
        release.set()
        th.join(timeout=5)
        assert result["r"].status_code == 200


# ── 요청 ID · 구조화 로그 ────────────────────────────────────────────────────


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_request_id_echoed_and_json_logs_never_include_token_or_audio(tmp_path):
    app = _app(tmp_path, token=TOKEN)
    logger = logging.getLogger("voice_server")
    capture = _Capture()
    logger.addHandler(capture)
    try:
        with TestClient(app) as c:
            r = c.post(
                "/v1/synthesize",
                json={"text": "안녕하세요 비밀 문장", "profile": "warm"},
                headers={**_auth(), "X-Request-Id": "my-req-123"},
            )
            assert r.status_code == 200 and r.headers["x-request-id"] == "my-req-123"
            assert r.json()["request_id"] == "my-req-123"

            auto = c.get("/health/live")
            assert auto.headers["x-request-id"].startswith("vr-")
            bad = c.get("/health/live", headers={"X-Request-Id": "bad id with space!"})
            assert bad.headers["x-request-id"].startswith("vr-")
            denied = c.post("/v1/synthesize", json={"text": "안녕"})
            assert denied.headers["x-request-id"].startswith("vr-")
    finally:
        logger.removeHandler(capture)

    access = [rec for rec in capture.records if getattr(rec, "event", "") == "request"]
    assert any(
        getattr(rec, "fields", {}).get("request_id") == "my-req-123"
        and rec.fields.get("path") == "/v1/synthesize"
        and rec.fields.get("status") == 200
        for rec in access
    )
    done = [rec for rec in capture.records if getattr(rec, "event", "") == "synthesize.done"]
    assert done and done[0].fields["voice_profile"] == "warm" and done[0].fields["chars"] > 0
    # 로그에 토큰·문장 본문·오디오가 남지 않는다
    dump = " ".join(JsonFormatter().format(rec) for rec in capture.records)
    assert TOKEN not in dump
    assert "안녕하세요 비밀 문장" not in dump
    assert "audio_base64" not in dump
    parsed = json.loads(JsonFormatter().format(done[0]))
    assert {"ts", "level", "service", "event", "request_id"}.issubset(parsed)
    assert parsed["event"] == "synthesize.done"


# ── 기준 음성 등록: 동의·권한 게이트 ──────────────────────────────────────────


def test_reference_voice_requires_all_consent_fields_and_writes_nothing_on_reject(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        cases = [
            ({"consent_confirmed": "false"}, ["consent_confirmed"]),
            ({"consent_confirmed": ""}, ["consent_confirmed"]),
            ({"owner": ""}, ["owner"]),
            ({"license": ""}, ["license"]),
            ({"purpose": ""}, ["purpose"]),
            (
                {"consent_confirmed": "false", "owner": "", "license": "", "purpose": ""},
                ["consent_confirmed", "owner", "license", "purpose"],
            ),
        ]
        for fields, missing in cases:
            r = register_reference(c, **fields)
            assert r.status_code == 422, (fields, r.text)
            body = r.json()
            assert body["error"] == "consent_required"
            assert body["missing"] == missing
        assert list((tmp_path / "refs").glob("*")) == []

        bad_license = register_reference(c, license="unknown-license")
        assert bad_license.status_code == 422
        assert bad_license.json()["error"] == "invalid_license"
        assert list((tmp_path / "refs").glob("*")) == []


@pytest.mark.parametrize(
    "voice_id",
    ["../evil", "a/b", "with space", "한글", ".hidden", "-dash", "a" * 65],
)
def test_reference_voice_rejects_unsafe_voice_ids(tmp_path, voice_id):
    app = _app(tmp_path)
    with TestClient(app) as c:
        r = register_reference(c, voice_id=voice_id)
        assert r.status_code == 422, (voice_id, r.text)
        assert r.json()["error"] == "invalid_voice_id"
        assert list((tmp_path / "refs").glob("*")) == []
    assert not (tmp_path / "evil.wav").exists()


def test_reference_voice_rejects_empty_voice_id_and_normalizes_uppercase(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        empty = register_reference(c, voice_id="")
        assert empty.status_code == 422
        upper = register_reference(c, voice_id="Character-A", wav=speech_wav(1.0))
        assert upper.status_code == 201 and upper.json()["voice_id"] == "character-a"
        assert (tmp_path / "refs" / "character-a.wav").is_file()


def test_reference_voice_rejects_bad_audio_and_too_short_or_too_large(tmp_path):
    app = _app(tmp_path, reference_max_bytes=100_000)
    with TestClient(app) as c:
        not_wav = register_reference(c, wav=b"not a wav file at all")
        assert not_wav.status_code == 422 and not_wav.json()["error"] == "invalid_audio"

        empty = register_reference(c, wav=b"")
        assert empty.status_code == 422 and empty.json()["error"] == "invalid_audio"

        too_short = register_reference(c, wav=speech_wav(0.3))
        assert too_short.status_code == 422 and too_short.json()["error"] == "audio_too_short"
        assert list((tmp_path / "refs").glob("*")) == []

    small_app = _app(tmp_path, reference_max_bytes=2000)
    with TestClient(small_app) as c2:
        too_large = register_reference(c2, wav=speech_wav(1.0))  # 16kHz PCM16 1초 = 32KB > 2000
        assert too_large.status_code == 413 and too_large.json()["error"] == "audio_too_large"
        assert list((tmp_path / "refs").glob("*")) == []


def test_reference_voice_registers_with_consent_metadata_and_safe_storage(tmp_path):
    app = _app(tmp_path)
    wav = speech_wav(1.0)
    with TestClient(app) as c:
        r = register_reference(c, voice_id="ttedon_A", wav=wav)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["voice_id"] == "ttedon_a" and body["stored"] is True
        assert body["consent_confirmed"] is True
        assert body["owner"] == "고나경" and body["license"] == "self_recorded"
        assert "본인 녹음" in body["purpose"]
        assert body["audio_sha256"] == hashlib.sha256(wav).hexdigest()
        assert body["size_bytes"] == len(wav) and body["sample_rate"] == 16000
        assert body["duration_s"] == pytest.approx(1.0)

        refs = tmp_path / "refs"
        files = sorted(p.name for p in refs.iterdir())
        assert files == ["ttedon_a.meta.json", "ttedon_a.wav", "ttedon_a.wav.consent.json"]
        assert (refs / "ttedon_a.wav").read_bytes() == wav
        if os.name != "nt":
            assert (refs / "ttedon_a.wav").stat().st_mode & 0o777 == 0o600
            assert (refs / "ttedon_a.meta.json").stat().st_mode & 0o777 == 0o600
        meta = json.loads((refs / "ttedon_a.meta.json").read_text(encoding="utf-8"))
        assert meta["consent_confirmed"] is True and meta["owner"] == "고나경"
        assert meta["audio_file"] == "ttedon_a.wav" and meta["audio_sha256"] == body["audio_sha256"]
        sidecar = json.loads((refs / "ttedon_a.wav.consent.json").read_text(encoding="utf-8"))
        assert sidecar["consent"] is True and sidecar["source"] == "self_recorded"
        assert sidecar["reference"] == "ttedon_a.wav"

        listed = c.get("/v1/voices")
        assert listed.status_code == 200
        assert listed.json()["count"] == 1
        summary = listed.json()["voices"][0]
        assert summary["voice_id"] == "ttedon_a"
        assert "path" not in summary and "audio" not in summary and "audio_base64" not in summary


def test_reference_voice_store_verifies_hash_and_consent_on_read(tmp_path):
    store = ReferenceVoiceStore(tmp_path / "refs")
    wav = speech_wav(1.0)
    ref = store.register(
        "char", wav, consent_confirmed=True, owner="고나경", license="licensed", purpose="안내"
    )
    assert store.get("char") is not None and store.ids() == ["char"]
    assert ref.consent_record()["source"] == "licensed"
    # 메타의 동의 기록을 지우면 쓰지 않는다
    meta_path = tmp_path / "refs" / "char.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["consent_confirmed"] = False
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert store.get("char") is None
    assert store.first() is None
