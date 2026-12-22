"""음성 API 운영 보강 (12/21 나경님 요청).

- 실제 STT·TTS 실패 → 502, 가짜 전사("안녕하세요")·무음을 정상 결과로 주지 않는다
- 운영(https 쿠키 또는 PRODUCTION_MODE)에서 키가 없으면 503 voice_not_configured
- 로컬·테스트(키 없음)는 지금처럼 stub, 화면은 provider="stub"으로 시험 모드를 구분한다
- 세션 인증, 녹음 파일 크기·형식 검증, 세션당 호출량 제한(429)
- 음성으로 받아 적은 말이라도 외부 발송·결제는 실행하지 않는다
"""

import http.client
import io
import json
import threading
import urllib.error

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.voice import audio
from app.voice.provider import OpenAIVoiceProvider, StubVoiceProvider

WAV = audio.stub_payload("내 이용권 남은 횟수 알려줘")


def upload(c, data=WAV, filename="voice.wav", content_type="audio/wav"):
    return c.post("/api/voice/transcribe", files={"file": (filename, data, content_type)})


def brief(c, **kw):
    return c.post("/api/voice/briefing", json={"include_audio": True, **kw})


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _openai(opener):
    return OpenAIVoiceProvider("sk-test-key", opener=opener)


@pytest.fixture
def use_provider():
    prev = app.state.voice_provider

    def _set(p):
        app.state.voice_provider = p

    yield _set
    app.state.voice_provider = prev


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(get_settings(), "session_cookie_secure", True, raising=False)


def _raise(exc):
    def opener(req, timeout):
        raise exc

    return opener


FAILURES = [
    urllib.error.URLError("offline"),
    urllib.error.HTTPError("u", 500, "err", None, None),
    TimeoutError(),
    ConnectionResetError(),
    http.client.RemoteDisconnected("bye"),
]


# ── 실제 호출 실패는 502, 가짜 결과 없음 ─────────────────────


@pytest.mark.parametrize("exc", FAILURES, ids=lambda e: type(e).__name__)
def test_stt_failure_is_502_not_a_fake_transcript(client, use_provider, exc):
    use_provider(_openai(_raise(exc)))
    r = upload(client)
    assert r.status_code == 502, r.text
    assert r.json()["error"] == "stt_failed"
    assert "transcript" not in r.json()


@pytest.mark.parametrize(
    "body", [b"not json", b"[]", b'{"text": null}', b'{"no_text": 1}', b"\xff\xfe"]
)
def test_stt_broken_response_is_502(client, use_provider, body):
    use_provider(_openai(lambda req, timeout: _Resp(body)))
    r = upload(client)
    assert r.status_code == 502 and r.json()["error"] == "stt_failed"


def test_stt_real_empty_speech_is_200_with_empty_text(client, use_provider):
    """실제로 불렀는데 말소리가 없으면 빈 글자 (화면이 '듣지 못했어요'로 안내)."""
    use_provider(_openai(lambda req, timeout: _Resp(b'{"text": "  "}')))
    r = upload(client)
    assert r.status_code == 200
    assert r.json()["transcript"] == "" and r.json()["provider"] == "openai"
    assert r.json()["warning"] is None


def test_stt_real_success(client, use_provider):
    use_provider(_openai(lambda req, timeout: _Resp('{"text": " 내 이용권 "}'.encode())))
    r = upload(client)
    assert r.status_code == 200
    assert (r.json()["transcript"], r.json()["provider"]) == ("내 이용권", "openai")


@pytest.mark.parametrize(
    "exc", [*FAILURES, ValueError("empty audio")], ids=lambda e: type(e).__name__
)
def test_tts_failure_is_502_not_silence(client, use_provider, exc):
    use_provider(_openai(_raise(exc)))
    for fmt in ("json", "audio"):
        r = brief(client, response_format=fmt)
        assert r.status_code == 502, r.text
        assert r.json()["error"] == "tts_failed"


def test_tts_empty_audio_is_502(client, use_provider):
    use_provider(_openai(lambda req, timeout: _Resp(b"")))
    r = brief(client)
    assert r.status_code == 502 and r.json()["error"] == "tts_failed"


def test_tts_real_success_returns_mp3(client, use_provider):
    use_provider(_openai(lambda req, timeout: _Resp(b"ID3fake-mp3")))
    r = brief(client)
    assert r.status_code == 200
    body = r.json()
    assert (body["provider"], body["audio_content_type"], body["warning"]) == (
        "openai",
        "audio/mpeg",
        None,
    )


def test_briefing_without_audio_needs_no_voice_provider(client, use_provider, production):
    """글 대본만 받을 때는 TTS를 부르지 않으니 키가 없어도 된다."""
    use_provider(StubVoiceProvider())
    r = client.post("/api/voice/briefing", json={"include_audio": False})
    assert r.status_code == 200 and r.json()["audio_base64"] is None


# ── 키 미설정: 로컬은 stub, 운영은 503 ──────────────────────


def test_no_key_locally_is_marked_stub(client):
    r = upload(client)
    assert r.status_code == 200 and r.json()["provider"] == "stub"
    b = brief(client)
    assert b.status_code == 200 and b.json()["provider"] == "stub"


def test_no_key_in_production_is_503(client, production):
    for r in (upload(client), brief(client), brief(client, response_format="audio")):
        assert r.status_code == 503, r.text
        assert r.json()["error"] == "voice_not_configured"


def test_production_mode_flag_also_counts_as_production():
    """PRODUCTION_MODE(#61 운영 설정)가 들어온 브랜치에서도 같은 기준으로 막는다."""
    from types import SimpleNamespace

    from app.api.voice import _is_production

    assert _is_production(SimpleNamespace(production_mode=True, session_cookie_secure=False))
    assert _is_production(SimpleNamespace(session_cookie_secure=True))
    assert not _is_production(SimpleNamespace(session_cookie_secure=False))


def test_production_with_key_uses_real_provider(client, use_provider, production):
    use_provider(_openai(lambda req, timeout: _Resp(b'{"text": "hi"}')))
    assert upload(client).status_code == 200


def test_production_upload_is_validated_before_key_check(client, production):
    """잘못된 파일은 키 여부와 상관없이 먼저 형식 오류로 알려 준다."""
    r = upload(client, data=b"hello", filename="voice.txt", content_type="text/plain")
    assert r.status_code == 415


# ── 세션 인증 · 파일 검증 ──────────────────────────────────


def test_voice_endpoints_require_session():
    with TestClient(app) as fresh:
        assert upload(fresh).status_code == 401
        assert brief(fresh).status_code == 401
        assert fresh.post("/api/agent/chat", json={"message": "안녕"}).status_code == 401


@pytest.mark.parametrize(
    ("data", "name", "ctype", "status"),
    [
        (b"", "voice.wav", "audio/wav", 400),
        (b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 64, "voice.exe", "audio/wav", 415),
        (audio.stub_payload("x", family="mp3"), "voice.wav", "audio/wav", 415),
        (b"<html>not audio</html>", "voice.webm", "audio/webm", 415),
        (WAV, "voice.wav", "image/png", 415),
    ],
)
def test_bad_recordings_are_rejected_without_calling_provider(
    client, use_provider, data, name, ctype, status
):
    calls = []
    use_provider(_openai(lambda req, timeout: calls.append(1) or _Resp(b'{"text":"x"}')))
    r = upload(client, data=data, filename=name, content_type=ctype)
    assert r.status_code == status, r.text
    assert calls == []


def test_oversized_recording_is_413(client, monkeypatch):
    monkeypatch.setattr(app.state, "voice_max_upload_bytes", 64, raising=False)
    r = upload(client, data=audio.stub_payload("x", seconds=1.0))
    assert r.status_code == 413 and r.json()["error"] == "file_too_large"


# ── 호출량 제한 ────────────────────────────────────────────


def test_voice_budget_is_per_session_and_shared_by_stt_and_tts(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 3, raising=False)
    assert upload(client).status_code == 200
    assert brief(client).status_code == 200
    assert upload(client).status_code == 200
    over = upload(client)
    assert over.status_code == 429
    assert over.json()["error"] == "voice_budget_exceeded"
    assert over.json()["budget"] == {"requests_used": 3, "requests_limit": 3}
    assert brief(client).status_code == 429
    # 글 대본만 받는 브리핑은 TTS를 안 부르니 계속 된다
    assert client.post("/api/voice/briefing", json={"include_audio": False}).status_code == 200


def test_voice_budget_is_counted_per_session_store():
    """세션마다 저장소가 따로라서 한 세션이 한도를 다 써도 다른 세션은 쓸 수 있다."""
    from types import SimpleNamespace

    from app.api.voice import _take_voice_budget
    from app.approval.store import InMemoryStore, now

    settings = SimpleNamespace(voice_max_requests_per_hour=1)
    a, b, t = InMemoryStore(), InMemoryStore(), now()
    assert _take_voice_budget(a, settings, t) is None
    assert _take_voice_budget(a, settings, t).status_code == 429
    assert _take_voice_budget(b, settings, t) is None


def test_rejected_uploads_do_not_use_budget(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 1, raising=False)
    for _ in range(3):
        assert upload(client, data=b"", filename="voice.wav").status_code == 400
    assert upload(client).status_code == 200


def test_concurrent_requests_never_exceed_budget(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 5, raising=False)
    codes: list[int] = []

    def go():
        codes.append(upload(client).status_code)

    threads = [threading.Thread(target=go) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes.count(200) == 5 and codes.count(429) == 7, codes


def test_budget_window_resets_after_an_hour(client, monkeypatch):
    from datetime import timedelta

    from app.api import voice as voice_api

    monkeypatch.setattr(get_settings(), "voice_max_requests_per_hour", 1, raising=False)
    real_now = voice_api.now
    assert upload(client).status_code == 200
    assert upload(client).status_code == 429
    monkeypatch.setattr(voice_api, "now", lambda: real_now() + timedelta(hours=1, seconds=1))
    assert upload(client).status_code == 200


# ── 음성으로 받아 적은 말도 발송·결제는 실행하지 않음 ─────────


@pytest.mark.parametrize(
    ("spoken", "reason"),
    [
        ("A필라테스에 환불 요청 문자 보내줘", "external_send_blocked"),
        ("남은 돈 송금해줘", "payment_blocked"),
        ("이용권 결제해 줘", "payment_blocked"),
    ],
)
def test_voice_transcript_cannot_send_or_pay(client, spoken, reason):
    text = upload(client, data=audio.stub_payload(spoken)).json()["transcript"]
    assert text == spoken
    before_outbox = client.get("/api/outbox").json()
    r = client.post("/api/agent/chat", json={"message": text, "channel": "voice"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["blocked"] and body["blocked"]["reason"] == reason
    assert client.get("/api/outbox").json() == before_outbox


def test_openai_request_never_carries_key_in_url_or_body():
    seen = {}

    def opener(req, timeout):
        seen["url"], seen["data"] = req.full_url, req.data
        seen["auth"] = req.get_header("Authorization")
        return _Resp(json.dumps({"text": "ok"}).encode())

    _openai(opener).transcribe(WAV, "audio/wav", 'a"\r\nb.wav', family="wav")
    assert "sk-test-key" not in seen["url"] and b"sk-test-key" not in seen["data"]
    assert seen["auth"] == "Bearer sk-test-key"
    assert b'filename="a___b.wav"' in seen["data"]  # 헤더 주입 방지
