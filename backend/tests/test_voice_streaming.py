"""음성 스트리밍 응답 (F04 · V5-08): 문장 델타·문장별 TTS 청크·재개·중단·격리.

실제 모델·마이크 없이 FakeProvider와 TestClient로 계약을 고정한다.
가짜 스트리밍(답 전체를 한 번에 합성)인지 아닌지는 provider.synthesize 호출 횟수와
문장별 audio 이벤트 index로 확인한다.
"""

import base64
import threading
import time

import pytest

from app.config import get_settings
from app.main import app
from app.voice import streaming
from app.voice.provider import SpeechResult
from app.voice.streaming import StreamHub


@pytest.fixture(autouse=True)
def _fresh_hub(monkeypatch):
    hub = StreamHub()
    monkeypatch.setattr(streaming, "HUB", hub)
    yield hub
    hub.clear()


class FakeAudioProvider:
    """실제 오디오를 주는 provider처럼 동작 (합성 호출을 기록)."""

    def __init__(self, *, name="openai", audio=b"RIFFfake-wave", delay=0.0, gate_at=1):
        self.name = name
        self.audio = audio
        self.delay = delay
        self.calls: list[tuple[str, dict]] = []
        self.gate: threading.Event | None = None
        self.gate_at = gate_at

    def available(self):
        return {"stt": True, "tts": True}

    def synthesize(self, text, *, voice=None, instructions=None):
        self.calls.append((text, {"voice": voice, "instructions": instructions}))
        if self.gate is not None and len(self.calls) >= self.gate_at:
            self.gate.wait(timeout=5)
        if self.delay:
            time.sleep(self.delay)
        return SpeechResult(
            audio=self.audio, content_type="audio/wav", provider=self.name, duration_s=0.2
        )


def _use_provider(monkeypatch, provider):
    before = app.state.voice_provider
    app.state.voice_provider = provider
    return before


def _stream(c, message="내 이용권 남은 횟수 알려줘", **kw):
    r = c.post("/api/agent/chat/stream", json={"message": message, **kw})
    return r


def _events(r):
    return streaming.parse_sse(r.text)


def test_stream_text_chunks_in_order_and_done_stub(client):
    r = _stream(client, "내 이용권 남은 횟수 알려줘")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-voice-stream-id"].startswith("st-")
    ev = _events(r)
    assert ev[0]["event"] == "start"
    assert ev[0]["provider"] == "stub" and ev[0]["tts"] is False
    texts = [e for e in ev if e["event"] == "text"]
    assert texts and [t["index"] for t in texts] == list(range(len(texts)))
    assert all(e["event"] != "audio" for e in ev)  # stub은 소리를 만들지 않는다
    done = ev[-1]
    assert done["event"] == "done" and done["intent"] == "passes"
    assert done["reply"] == " ".join(t["text"] for t in texts)
    assert done["tool_calls"][0]["tool"] == "passes"
    assert done["audio_chunks"] == 0 and done["tts"] is False
    assert done["budget"]["requests_used"] == 1


def test_stream_synthesizes_per_sentence_chunks_with_audio_provider(client, monkeypatch):
    p = FakeAudioProvider(name="openai")
    before = _use_provider(monkeypatch, p)
    try:
        r = _stream(client, "오늘 브리핑해 줘")
        assert r.status_code == 200, r.text
        ev = _events(r)
        texts = [e for e in ev if e["event"] == "text"]
        audios = [e for e in ev if e["event"] == "audio"]
        assert len(texts) >= 2, texts  # 브리핑은 여러 문장 → 문장별 청크
        assert [a["index"] for a in audios] == [t["index"] for t in texts]
        # 문장마다 provider.synthesize를 따로 호출했다 (전체를 한 번에 합성하지 않음)
        assert len(p.calls) == len(texts)
        assert [c[0] for c in p.calls] == [t["text"] for t in texts]
        first = audios[0]
        assert first["provider"] == "openai" and first["content_type"] == "audio/wav"
        assert base64.b64decode(first["audio_base64"]) == b"RIFFfake-wave"
        done = ev[-1]
        assert done["event"] == "done" and done["audio_chunks"] == len(audios)
        assert done["tts"] is True and done["tts_failed"] is False
        # 문장 순서 유지: text index 순서와 audio index 순서가 같다
        assert [e["index"] for e in ev if e["event"] in ("text", "audio")] == sorted(
            e["index"] for e in ev if e["event"] in ("text", "audio")
        )
    finally:
        app.state.voice_provider = before


def test_stream_tts_failure_keeps_text_and_marks_flag(client, monkeypatch):
    class Boom(FakeAudioProvider):
        def synthesize(self, text, *, voice=None, instructions=None):
            raise RuntimeError("tts down")

    before = _use_provider(monkeypatch, Boom())
    try:
        r = _stream(client, "오늘 브리핑해 줘")
        ev = _events(r)
        assert [e for e in ev if e["event"] == "text"]
        assert not [e for e in ev if e["event"] == "audio"]
        done = ev[-1]
        assert done["event"] == "done" and done["tts_failed"] is True and done["tts"] is False
    finally:
        app.state.voice_provider = before


def test_stream_privacy_summary_redacts_money_and_names(client, monkeypatch):
    fake_reply = {
        "reply": "민지님, 남은 환불 금액은 1,620,000원이에요. 연락처 010-1234-5678.",
        "intent": "overview",
        "tool_calls": [],
        "data": {},
        "goals": [],
        "briefing": None,
        "pending_confirmation": None,
        "blocked": None,
        "budget": {
            "requests_used": 1,
            "requests_limit": 120,
            "tokens_used": 10,
            "tokens_limit": 60000,
        },
    }
    monkeypatch.setattr(streaming.assistant, "run_chat", lambda *a, **k: fake_reply)
    # 기본값 privacy=summary
    ev = _events(_stream(client, "환불 얼마야"))
    done = ev[-1]
    assert "1,620,000원" not in done["reply"] and "금액" in done["reply"]
    assert "민지님" not in done["reply"] and "고객님" in done["reply"]
    assert "010-1234-5678" not in done["reply"]
    assert done["privacy"] == "summary" and done["privacy_applied"] is True
    joined = " ".join(e["text"] for e in ev if e["event"] == "text")
    assert "1,620,000원" not in joined

    # 공용 공간 보호를 끄면(full) 원문 그대로 읽는다
    cur = client.get("/api/voice/preferences").json()
    saved = client.patch(
        "/api/voice/preferences", json={"privacy": "full", "expected_version": cur["version"]}
    )
    assert saved.status_code == 200
    done2 = _events(_stream(client, "환불 얼마야"))[-1]
    assert "1,620,000원" in done2["reply"] and done2["privacy"] == "full"
    assert done2["privacy_applied"] is False


def test_stream_cancel_stops_remaining_audio_chunks(client):
    """중단하면 남은 문장의 TTS 합성을 멈춘다(호출을 아낀다)."""
    hub = StreamHub()
    store = app.state.store
    p = FakeAudioProvider(name="openai", gate_at=2)
    p.gate = threading.Event()
    job = streaming.start_stream(
        store, p, get_settings(), message="오늘 브리핑해 줘", channel="voice", hub=hub
    )
    # 첫 문장 audio는 나오고, 두 번째 문장 합성이 시작될 때까지 기다린다
    deadline = time.time() + 5
    while time.time() < deadline and len(p.calls) < 2:
        time.sleep(0.01)
    assert len(p.calls) == 2
    assert [e["event"] for e in job.events].count("audio") == 1
    assert hub.cancel(job.stream_id, streaming.owner_of(store)) is True
    p.gate.set()
    deadline = time.time() + 5
    while time.time() < deadline and not job.done:
        time.sleep(0.01)
    assert job.done
    ev = job.events
    audios = [e for e in ev if e["event"] == "audio"]
    assert len(audios) == 1  # 첫 문장만 재생, 나머지는 취소·폐기
    assert len(p.calls) == 2  # 세 번째 문장부터는 합성하지 않는다
    assert ev[-1]["event"] == "done" and ev[-1]["cancelled"] is True


def test_stream_resume_after_and_session_isolation(client):
    r = _stream(client, "오늘 브리핑해 줘")
    sid = r.headers["x-voice-stream-id"]
    ev = _events(r)
    assert len(ev) >= 3
    res = client.get(f"/api/agent/chat/stream/{sid}?after=2")
    assert res.status_code == 200
    assert _events(res) == ev[2:]
    after_end = client.get(f"/api/agent/chat/stream/{sid}?after={len(ev)}")
    assert after_end.status_code == 200 and _events(after_end) == []
    assert client.get("/api/agent/chat/stream/st-nope").status_code == 404

    # 다른 세션에서는 같은 stream_id를 볼 수 없다 (격리)
    from app.api.deps import get_store
    from app.approval.store import InMemoryStore

    other = InMemoryStore()
    before = app.dependency_overrides.get(get_store)
    app.dependency_overrides[get_store] = lambda: other
    try:
        assert client.get(f"/api/agent/chat/stream/{sid}?after=0").status_code == 404
        assert client.post(f"/api/agent/chat/stream/{sid}/cancel").status_code == 404
    finally:
        if before is not None:
            app.dependency_overrides[get_store] = before
        else:
            app.dependency_overrides.pop(get_store, None)


def test_stream_cancel_endpoint(client):
    store = app.state.store
    job = streaming.HUB.create("st-manual", streaming.owner_of(store))
    streaming.HUB.publish(job, {"event": "start", "stream_id": "st-manual"})
    r = client.post("/api/agent/chat/stream/st-manual/cancel")
    assert r.status_code == 200 and r.json()["cancelled"] is True
    assert job.cancelled is True
    again = client.post("/api/agent/chat/stream/st-manual/cancel")
    assert again.status_code == 200 and again.json()["already"] is True
    assert client.post("/api/agent/chat/stream/st-nope/cancel").status_code == 404


def test_stream_budget_error_is_an_event(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_chat_max_requests_per_hour", 0)
    r = _stream(client, "내 이용권 알려줘")
    assert r.status_code == 200  # 스트림은 열리고 이벤트로 오류를 알린다
    ev = _events(r)
    assert ev[0]["event"] == "start"
    last = ev[-1]
    assert last["event"] == "error" and last["code"] == "request_budget_exceeded"
    assert last["retryable"] is True and 1 <= last["retry_after_s"] <= 3600


def test_stream_invalid_and_budget_429(client, monkeypatch):
    r = client.post("/api/agent/chat/stream", json={"message": "   "})
    assert r.status_code == 422 and r.json()["error"] == "invalid_message"
    r = client.post("/api/agent/chat/stream", json={"message": ""})
    assert r.status_code == 422

    p = FakeAudioProvider(name="openai")
    before = _use_provider(monkeypatch, p)
    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 1)
    try:
        first = _stream(client, "내 이용권 알려줘")
        assert first.status_code == 200
        second = _stream(client, "내 이용권 알려줘")
        assert second.status_code == 429 and second.json()["error"] == "voice_budget_exceeded"
    finally:
        app.state.voice_provider = before


def test_stream_post_requires_session():
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        assert c.post("/api/agent/chat/stream", json={"message": "안녕"}).status_code == 401
        assert c.get("/api/agent/chat/stream/st-x").status_code == 401
        assert c.post("/api/agent/chat/stream/st-x/cancel").status_code == 401


def test_split_sentences_limits_and_truncation():
    chunks, truncated = streaming.split_sentences("하나. 둘! 셋?")
    assert chunks == ["하나.", "둘!", "셋?"] and truncated is False
    many = " ".join(f"문장 {i}예요." for i in range(12))
    chunks, truncated = streaming.split_sentences(many)
    assert len(chunks) == streaming.MAX_STREAM_CHUNKS and truncated is True
    long_one = "가" * 400
    chunks, _ = streaming.split_sentences(long_one)
    assert all(len(c) <= streaming.SENTENCE_MAX_CHARS for c in chunks)
    assert "".join(chunks) == long_one
    assert streaming.split_sentences("  ") == ([], False)


def test_stream_capabilities_document_streaming(client):
    caps = client.get("/api/voice/capabilities").json()
    assert caps["streaming"]["text"] == "sentence_delta_sse"
    assert caps["partial_stt"]["endpoint"] == "POST /api/voice/transcribe/partial"
    assert caps["partial_stt"]["providers"] == ["local"]
    assert caps["limits"]["stream_max_chunks"] == streaming.MAX_STREAM_CHUNKS
    names = [a["name"] for a in caps["adapters"]]
    assert "silero-vad" in names and "openvoice-v2" in names
    assert caps["vad"]["fallback"] == "energy_rms_wav"


def test_stream_voice_command_cannot_approve_or_send(client):
    """음성 스트림으로 승인·발송을 시켜도 실행되지 않는다 (F05 · V5-13)."""
    from tests.test_goal_lifecycle import _action_case, _goal, _store

    case = _action_case(client)
    g = _goal(client, case["case_id"])
    store = _store()
    outbox_before = len(store.list_outbox())
    drafts_before = len(list(store.list_records(case["case_id"])))

    done = _events(_stream(client, "이용권 승인해 줘"))[-1]
    assert done["event"] == "done"
    assert done["pending_confirmation"] is not None  # 확인 카드만, 실행 없음
    assert done["intent"] == "action_confirm"

    done2 = _events(_stream(client, "메일로 요청서 보내 줘"))[-1]
    assert done2["event"] == "done" and done2["blocked"]["reason"] == "external_send_blocked"

    assert len(store.list_outbox()) == outbox_before
    assert len(list(store.list_records(case["case_id"]))) == drafts_before
    assert client.get(f"/api/goals/{g['goal_id']}").status_code == 200


def test_streams_are_isolated_between_sessions(client):
    """한 세션의 스트림 기록·목록은 다른 세션 저장소에서 보이지 않는다."""
    from app.api.deps import get_store
    from app.approval.store import InMemoryStore

    first = _events(_stream(client, "내 이용권 남은 횟수 알려줘"))
    assert first[-1]["event"] == "done"
    other = InMemoryStore()
    before = app.dependency_overrides.get(get_store)
    app.dependency_overrides[get_store] = lambda: other
    try:
        r = _stream(client, "내 이용권 남은 횟수 알려줘")
        done = _events(r)[-1]
        assert done["event"] == "done" and "등록된 이용권이 없어요" in done["reply"]
    finally:
        if before is not None:
            app.dependency_overrides[get_store] = before
        else:
            app.dependency_overrides.pop(get_store, None)


class _LocalFake:
    name = "local"

    def __init__(self, transcript="환불 얼마", fail=False):
        self.transcript, self.fail = transcript, fail
        self.calls = 0

    def available(self):
        return {"stt": True, "tts": True}

    def transcribe(self, data, content_type, filename, *, family=None, language=None):
        from app.voice.provider import TranscriptionResult

        self.calls += 1
        if self.fail:
            raise RuntimeError("whisper down")
        return TranscriptionResult(
            transcript=self.transcript, duration_s=1.2, provider="local", language="ko"
        )


def test_partial_transcription_only_for_local_provider(client, monkeypatch):
    from app.voice import audio

    wav = audio.stub_payload("환불", seconds=1.0)
    # stub(기본)은 유료 호출/가짜 부분 인식을 막기 위해 422 partial_unsupported
    r = client.post(
        "/api/voice/transcribe/partial",
        files={"file": ("p.wav", wav, "audio/wav")},
    )
    assert r.status_code == 422 and r.json()["error"] == "partial_unsupported"

    fake = _LocalFake()
    before = _use_provider(monkeypatch, fake)
    try:
        r = client.post(
            "/api/voice/transcribe/partial",
            files={"file": ("p.wav", wav, "audio/wav")},
        )
        assert r.status_code == 200, r.text
        assert r.json() == {
            "transcript": "환불 얼마",
            "provider": "local",
            "final": False,
            "duration_s": 1.2,
        }
        assert fake.calls == 1
        # wav가 아닌 업로드는 거절
        bad = client.post(
            "/api/voice/transcribe/partial",
            files={"file": ("p.mp3", audio.stub_payload("x", family="mp3"), "audio/mpeg")},
        )
        assert bad.status_code == 415 and bad.json()["error"] == "audio_format_mismatch"
        # 용량 한도(2MB) 초과
        big = client.post(
            "/api/voice/transcribe/partial",
            files={"file": ("p.wav", b"RIFF" + b"\x00" * (2 * 1024 * 1024 + 10), "audio/wav")},
        )
        assert big.status_code in (413, 415, 400)
    finally:
        app.state.voice_provider = before

    boom = _LocalFake(fail=True)
    before = _use_provider(monkeypatch, boom)
    try:
        r = client.post(
            "/api/voice/transcribe/partial",
            files={"file": ("p.wav", wav, "audio/wav")},
        )
        assert r.status_code == 502 and r.json()["error"] == "stt_failed"
    finally:
        app.state.voice_provider = before
