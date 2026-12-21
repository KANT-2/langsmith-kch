"""음성 에이전트 (Wave 4 / 07): STT·TTS stub, 오디오 검증, 브리핑, /api/agent/chat."""

import base64
import urllib.error

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.voice import audio
from app.voice.provider import (
    OpenAIVoiceProvider,
    STTProvider,
    StubVoiceProvider,
    TTSProvider,
    VoiceProviderError,
    make_voice_provider,
)
from tests.test_flow import CLOSURE, notice


def upload(c, data: bytes, filename="voice.wav", content_type="audio/wav"):
    return c.post("/api/voice/transcribe", files={"file": (filename, data, content_type)})


def chat(c, message: str, **kw):
    return c.post("/api/agent/chat", json={"message": message, **kw})


# ---------------- STT · TTS ----------------


def test_stub_provider_implements_both_interfaces():
    stub = StubVoiceProvider()
    assert isinstance(stub, STTProvider) and isinstance(stub, TTSProvider)
    assert isinstance(make_voice_provider(get_settings()), (STTProvider, TTSProvider))


def test_transcribe_wav_stub(client):
    data = audio.stub_payload("내 이용권 남은 횟수 알려줘", seconds=0.5)
    r = upload(client, data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "내 이용권 남은 횟수 알려줘"
    assert body["provider"] == "stub"
    assert body["format"] == "wav"
    assert body["content_type"] == "audio/wav"
    assert body["size_bytes"] == len(data)
    assert body["duration_s"] == pytest.approx(0.5, abs=0.01)
    assert body["language"] == "ko"
    assert body["filename"] == "voice.wav"


@pytest.mark.parametrize(
    ("family", "ext", "mime"),
    [
        ("mp3", ".mp3", "audio/mpeg"),
        ("m4a", ".m4a", "audio/mp4"),
        ("webm", ".webm", "audio/webm"),
        ("ogg", ".ogg", "audio/ogg"),
    ],
)
def test_transcribe_other_formats_accepted(client, family, ext, mime):
    data = audio.stub_payload("오늘 알림 알려줘", family=family)
    r = upload(client, data, filename=f"voice{ext}", content_type=mime)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "오늘 알림 알려줘"
    assert body["format"] == family
    assert body["duration_s"] > 0


def test_transcribe_rejects_bad_uploads(client, monkeypatch):
    # 빈 파일
    r = upload(client, b"")
    assert r.status_code == 400 and r.json()["error"] == "empty_file"
    # 허용하지 않는 확장자
    r = upload(client, b"hello world", filename="note.txt", content_type="text/plain")
    assert r.status_code == 415 and r.json()["error"] == "unsupported_file_type"
    # 확장자와 MIME 불일치
    r = upload(client, audio.stub_payload("x"), filename="voice.wav", content_type="audio/mpeg")
    assert r.status_code == 415 and r.json()["error"] == "unsupported_file_type"
    # 확장자와 실제 내용(매직 바이트) 불일치
    r = upload(client, audio.stub_payload("x", family="mp3"), filename="voice.wav")
    assert r.status_code == 415 and r.json()["error"] == "audio_format_mismatch"
    r = upload(client, b"not audio at all", filename="voice.ogg", content_type="audio/ogg")
    assert r.status_code == 415 and r.json()["error"] == "audio_format_mismatch"
    # 크기 제한
    monkeypatch.setattr(app.state, "voice_max_upload_bytes", 64, raising=False)
    r = upload(client, audio.stub_payload("x", seconds=1.0))
    assert r.status_code == 413 and r.json()["error"] == "file_too_large"


def test_transcribe_requires_session():
    with TestClient(app) as fresh:
        r = upload(fresh, audio.stub_payload("x"))
        assert r.status_code == 401


def test_openai_provider_raises_instead_of_stub_on_network_error():
    """실제 호출이 실패하면 가짜 전사·무음으로 대체하지 않는다 (API가 502로 돌려준다)."""

    def boom(req, timeout):
        raise urllib.error.URLError("offline")

    provider = OpenAIVoiceProvider("sk-test-key", opener=boom)
    with pytest.raises(VoiceProviderError) as stt:
        provider.transcribe(audio.stub_payload("테스트 문장"), "audio/wav", "a.wav", family="wav")
    assert stt.value.code == "stt_failed"
    with pytest.raises(VoiceProviderError) as tts:
        provider.synthesize("안녕하세요")
    assert tts.value.code == "tts_failed"


# ---------------- 브리핑 ----------------


def test_briefing_json_with_audio(client):
    r = client.post("/api/voice/briefing", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["scope"] == "today" and body["focus"] == "full"
    assert "브리핑" in body["script"]
    assert body["provider"] == "stub"
    assert body["audio_content_type"] == "audio/wav"
    raw = base64.b64decode(body["audio_base64"])
    assert raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    assert body["audio_size_bytes"] == len(raw)
    assert body["item_count"] == 0  # 알림·만료 없음
    assert body["generated_at"]


def test_briefing_summarizes_notifications_and_scope(client):
    notice(client, body=CLOSURE, pass_id="pass-a")
    r = client.post("/api/voice/briefing", json={"scope": "today"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["item_count"] >= 1
    assert "운영을 종료한대요" in body["script"] or "확인" in body["script"]

    week = client.post(
        "/api/voice/briefing", json={"scope": "week", "focus": "notifications"}
    ).json()
    assert week["focus"] == "notifications"
    assert "알림" in week["script"]
    assert "이용권" not in week["script"] or "알림" in week["script"]


def test_briefing_audio_response_and_options(client):
    r = client.post("/api/voice/briefing", json={"response_format": "audio"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/wav")
    assert r.headers["x-voice-provider"] == "stub"
    assert r.content[:4] == b"RIFF"

    no_audio = client.post("/api/voice/briefing", json={"include_audio": False}).json()
    assert no_audio["audio_base64"] is None and no_audio["audio_content_type"] is None
    assert no_audio["provider"] == "stub"

    bad = client.post(
        "/api/voice/briefing", json={"include_audio": False, "response_format": "audio"}
    )
    assert bad.status_code == 422 and bad.json()["error"] == "audio_disabled"

    custom = client.post(
        "/api/voice/briefing",
        json={"script": "나경님, 테스트 대본이에요.", "scope": "week"},
    ).json()
    assert custom["script"] == "나경님, 테스트 대본이에요."
    assert custom["scope"] == "week"

    invalid = client.post("/api/voice/briefing", json={"scope": "month"})
    assert invalid.status_code == 422


# ---------------- /api/agent/chat ----------------


def test_chat_reads_passes_tool(client):
    r = chat(client, "내 이용권 남은 횟수 알려줘")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == "passes"
    assert body["tool_calls"][0]["tool"] == "passes"
    assert body["tool_calls"][0]["count"] == 4
    rows = {p["pass_id"]: p for p in body["data"]["passes"]}
    assert rows["pass-a"]["remaining_sessions"] == 32
    assert "32회" in body["reply"]
    assert body["pending_confirmation"] is None and body["blocked"] is None
    assert body["budget"]["requests_used"] == 1

    one = chat(client, "이 이용권 몇 회 남았어?", pass_id="pass-a").json()
    assert one["data"]["passes"][0]["pass_id"] == "pass-a"
    assert "남은 횟수는 32회예요" in one["reply"]
    assert chat(client, "남은 횟수", pass_id="pass-nope").status_code == 404


def test_chat_reads_cases_and_notifications(client):
    empty = chat(client, "최근 사건 어떻게 됐어?").json()
    assert empty["intent"] == "cases"
    assert empty["tool_calls"][0]["tool"] == "cases" and empty["tool_calls"][0]["count"] == 0
    assert "없어요" in empty["reply"]

    notice(client, body=CLOSURE, pass_id="pass-a")
    cases = chat(client, "최근 사건 어떻게 됐어?").json()
    assert cases["tool_calls"][0]["count"] == 1
    assert cases["data"]["cases"][0]["notice_type"] == "closure"

    notes = chat(client, "새 알림 있어?").json()
    assert notes["intent"] == "notifications"
    assert notes["tool_calls"][0]["tool"] == "notifications"
    assert notes["tool_calls"][0]["count"] >= 1
    assert "확인할 알림" in notes["reply"]


def test_chat_briefing_and_overview(client):
    b = chat(client, "오늘 브리핑 들려줘").json()
    assert b["intent"] == "briefing"
    assert "브리핑" in b["reply"]
    assert {c["tool"] for c in b["tool_calls"]} == {"notifications", "passes"}

    o = chat(client, "지금 뭐 있어?").json()
    assert o["intent"] == "overview"
    assert {c["tool"] for c in o["tool_calls"]} == {"passes", "notifications"}


def test_chat_change_returns_confirmation_card_without_executing(client):
    before = client.get("/api/passes/pass-a").json()
    r = chat(client, "이용권 사용 1회 기록해줘", pass_id="pass-a")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == "action_confirm"
    card = body["pending_confirmation"]
    assert card is not None and card["requires_confirmation"] is True
    assert card["action"] == "record_usage" and card["status"] == "pending"
    assert card["confirmation_id"].startswith("conf-")
    assert card["expires_at"] > card["created_at"]
    assert card["details"]["pass_id"] == "pass-a"
    # 아무것도 바뀌지 않았다
    after = client.get("/api/passes/pass-a").json()
    assert after["usage"] == before["usage"]
    assert after["contract"]["version"] == before["contract"]["version"]
    assert app.state.store.get_doc("pending_confirmation", card["confirmation_id"]) is not None

    ren = chat(client, "내 이름 바꿔줘").json()
    assert ren["pending_confirmation"]["action"] == "update_profile"


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("A필라테스에 메일 보내줘", "external_send_blocked"),
        ("문자로 환불 요청 발송해줘", "external_send_blocked"),
        ("카드 할부 3회차 결제해줘", "payment_blocked"),
        ("계좌로 송금해줘", "payment_blocked"),
    ],
)
def test_chat_blocks_external_send_and_payment(client, message, reason):
    outbox_before = client.get("/api/outbox").json()
    records_before = client.get("/api/records").json()
    r = chat(client, message)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["blocked"]["reason"] == reason
    assert body["pending_confirmation"] is None
    assert body["intent"].startswith("blocked_")
    # 외부로 나가는 동작·모의 발송함 기록이 생기지 않는다
    assert client.get("/api/outbox").json() == outbox_before
    assert client.get("/api/records").json() == records_before


def test_chat_read_question_with_payment_word_is_not_blocked(client):
    body = chat(client, "결제 내역 알려줘").json()
    assert body["blocked"] is None
    assert body["pending_confirmation"] is None


def test_chat_budget_limits(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_chat_max_requests_per_hour", 1, raising=False)
    first = chat(client, "오늘 알림 알려줘")
    assert first.status_code == 200
    second = chat(client, "오늘 알림 알려줘")
    assert second.status_code == 429
    assert second.json()["error"] == "request_budget_exceeded"
    assert second.json()["budget"]["requests_limit"] == 1

    monkeypatch.setattr(settings, "agent_chat_max_requests_per_hour", 100, raising=False)
    monkeypatch.setattr(settings, "agent_chat_max_tokens_per_hour", 2, raising=False)
    # 한 시간 창이 아직 차 있으니 새 세션의 기록 대신 토큰 계산을 직접 확인한다
    from app.approval.store import InMemoryStore
    from app.voice import assistant

    fresh = InMemoryStore()
    with pytest.raises(assistant.ChatBudgetExceeded) as exc:
        assistant.run_chat(fresh, "이용권 남은 횟수 알려줘", settings=settings)
    assert exc.value.code == "token_budget_exceeded"


def test_chat_message_validation(client):
    too_long = chat(client, "가" * 2001)
    assert too_long.status_code == 422
    blank = chat(client, "   ")
    assert blank.status_code == 422 and blank.json()["error"] == "invalid_message"
    assert chat(client, "").status_code == 422


def test_chat_read_only_has_no_side_effects(client):
    before_outbox = client.get("/api/outbox").json()
    before_cases = client.get("/api/cases").json()
    for msg in ("내 이용권 알려줘", "최근 사건 있어?", "새 알림 있어?", "오늘 브리핑"):
        assert chat(client, msg).status_code == 200
    assert client.get("/api/outbox").json() == before_outbox
    assert client.get("/api/cases").json() == before_cases
