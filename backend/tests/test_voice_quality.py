"""음성 품질·지연 측정 (F06) 단위 테스트 — 순수 계산과 가짜 HTTP 응답만 쓴다(실측 아님)."""

import io
import json
import urllib.error

import pytest

from app.voice import privacy, streaming
from app.voice.quality import (
    QualitySummary,
    TurnMetrics,
    extract_sse_event_times,
    ms_between,
    percentile,
    summarize_latencies,
)


def _sse_bytes(events: list[dict]) -> bytes:
    return "".join(streaming.sse_line(e) for e in events).encode("utf-8")


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._lines = io.BytesIO(body).readlines()
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def readline(self):
        return self._lines.pop(0) if self._lines else b""

    def read(self):
        return b"".join(self._lines)


class FakeOpener:
    def __init__(self, responses: list, session_cookie="kch_session=abc; Path=/; HttpOnly"):
        self.responses = list(responses)
        self.requests: list = []
        self.session_cookie = session_cookie

    def open(self, req, timeout=None):
        self.requests.append(req)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if getattr(req, "full_url", "").endswith("/api/session"):

            class R(FakeResponse):
                headers = {"Set-Cookie": self.session_cookie}

            return R(json.dumps({"ok": True}).encode())
        return item


def test_percentile_and_summary_math():
    assert percentile([], 50) is None
    assert percentile([10], 95) == 10
    assert percentile([100, 200, 300, 400], 50) == 250.0
    assert percentile([100, 200, 300, 400], 90) == 370.0
    s = summarize_latencies([100, 200, 300, 400])
    assert s["count"] == 4 and s["p50"] == 250.0 and s["mean"] == 250.0
    assert s["min"] == 100.0 and s["max"] == 400.0
    assert summarize_latencies([])["count"] == 0 and summarize_latencies([])["p50"] is None
    assert ms_between(10.0, 10.125) == 125.0
    assert ms_between(10.0, 9.0) == 0.0


def test_quality_summary_reports_success_rate_and_recovery():
    q = QualitySummary(
        turns=[
            TurnMetrics(
                case="a",
                ok=True,
                first_text_ms=120,
                first_audio_ms=420,
                stt_ms=800,
                tts_ms=300,
                total_ms=1500,
                chunks=3,
                audio_chunks=3,
                provider="local",
                tts_available=True,
                interrupt_ms=150,
                errors=0,
            ),
            TurnMetrics(case="b", ok=False, errors=1, recovered=1),
        ]
    )
    rep = q.report()
    assert rep["turns"] == 2 and rep["conversation_success_rate"] == 0.5
    assert rep["first_response_ms"]["p50"] == 120.0
    assert rep["first_audio_ms"]["max"] == 420.0
    assert rep["stt_ms"]["count"] == 1 and rep["tts_ms"]["mean"] == 300.0
    assert rep["interrupt_ms"]["p95"] == 150.0
    assert rep["error_recovery"] == {"errors": 1, "recovered": 1}
    assert rep["real_audio_turns"] == 1


def test_extract_sse_event_times_first_text_and_audio():
    events = [
        {"event": "start", "stream_id": "st-1", "provider": "local", "tts": True},
        {"event": "text", "index": 0, "text": "하나."},
        {"event": "audio", "index": 0},
        {"event": "text", "index": 1, "text": "둘."},
        {"event": "audio", "index": 1},
        {"event": "done", "tts": True},
    ]
    times = [0.0, 0.10, 0.30, 0.32, 0.55, 0.80]
    info = extract_sse_event_times(list(zip(times, events, strict=True)), 0.0)
    assert info["first_text_ms"] == 100.0
    assert info["first_audio_ms"] == 300.0
    assert info["total_ms"] == 800.0
    assert info["chunks"] == 2 and info["audio_chunks"] == 2
    assert info["provider"] == "local" and info["tts_available"] is True and info["done"] is True


def test_probe_stream_measures_real_timings_from_sse_lines():
    import scripts.voice_quality_check as qc

    body = _sse_bytes(
        [
            {"event": "start", "stream_id": "st-1", "provider": "openai", "tts": True},
            {"event": "text", "index": 0, "text": "안녕하세요."},
            {"event": "audio", "index": 0, "audio_base64": "AA=="},
            {"event": "done", "reply": "안녕하세요.", "provider": "openai", "tts": True},
        ]
    )
    # data: 줄마다 clock(): 시작 0.0 → start 0.06 → text 0.12 → audio 0.34 → done 0.40
    ticks = iter([0.0, 0.06, 0.12, 0.34, 0.40])
    clock = lambda: next(ticks, 0.40)  # noqa: E731
    opener = FakeOpener([FakeResponse(body)])
    info = qc.probe_stream(opener, "http://x", "kch_session=abc", "안녕", clock=clock)
    assert info["ok"] is True
    assert info["first_text_ms"] == 120.0
    assert info["first_audio_ms"] == 340.0
    assert info["total_ms"] == 400.0
    assert info["chunks"] == 1 and info["audio_chunks"] == 1
    assert info["reply"] == "안녕하세요."


def test_probe_stream_reports_errors_without_numbers():
    import scripts.voice_quality_check as qc

    err = urllib.error.HTTPError(
        "http://x", 429, "Too Many", {}, io.BytesIO(b'{"error":"voice_budget_exceeded"}')
    )
    info = qc.probe_stream(FakeOpener([err]), "http://x", None, "안녕")
    assert info["ok"] is False and info["http_status"] == 429
    assert "voice_budget_exceeded" in info["detail"]

    net = urllib.error.URLError("down")
    info2 = qc.probe_stream(FakeOpener([net]), "http://x", None, "안녕")
    assert info2["ok"] is False and info2["error"] == "URLError"


def test_run_checks_flags_stub_audio_and_real_audio():
    import scripts.voice_quality_check as qc

    stub_body = _sse_bytes(
        [
            {"event": "start", "provider": "stub", "tts": False},
            {"event": "text", "index": 0, "text": "안녕하세요."},
            {"event": "done", "reply": "안녕하세요.", "provider": "stub", "tts": False},
        ]
    )
    out = qc.run_checks(FakeOpener([FakeResponse(stub_body)]), "http://x", "c", ("안녕",))
    assert out["ran"] is True
    assert out["real_audio_measured"] is False
    assert "stub" in out["audio_note"] or "0개" in out["audio_note"]
    assert out["summary"]["real_audio_turns"] == 0

    real_body = _sse_bytes(
        [
            {"event": "start", "provider": "openai", "tts": True},
            {"event": "text", "index": 0, "text": "안녕하세요."},
            {"event": "audio", "index": 0, "audio_base64": "AA=="},
            {"event": "done", "reply": "안녕하세요.", "provider": "openai", "tts": True},
        ]
    )
    out2 = qc.run_checks(FakeOpener([FakeResponse(real_body)]), "http://x", "c", ("안녕",))
    assert out2["real_audio_measured"] is True
    assert out2["summary"]["real_audio_turns"] == 1
    assert out2["summary"]["first_audio_ms"]["count"] == 1


def test_probe_transcribe_timing_and_metrics(tmp_path):
    import scripts.voice_quality_check as qc
    from app.voice.metrics import evaluate_transcript

    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF0000WAVEfmt ")
    payload = json.dumps(
        {
            "transcript": "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요.",
            "provider": "local",
            "duration_s": 2.5,
        }
    ).encode()
    ticks = iter([10.0, 10.75])
    info = qc.probe_transcribe(
        FakeOpener([FakeResponse(payload)]), "http://x", "c", wav, clock=lambda: next(ticks)
    )
    assert info["ok"] is True and info["stt_ms"] == 750.0 and info["provider"] == "local"
    m = evaluate_transcript(
        "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요.", info["transcript"]
    )
    assert m["cer"] == 0.0 and m["entity_exact"] is True


def test_quality_main_without_server_reports_not_run(monkeypatch, capsys):
    import scripts.voice_quality_check as qc

    class DownOpener:
        def open(self, req, timeout=None):
            raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(qc, "build_opener", lambda: DownOpener())
    code = qc.main(["--base-url", "http://127.0.0.1:9"])
    assert code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["ran"] is False and "server_unreachable" in out["reason"]


def test_start_session_requires_cookie_and_returns_cookie():
    import scripts.voice_quality_check as qc

    opener = FakeOpener([None])
    assert qc.start_session(opener, "http://x") == "kch_session=abc"

    class NoCookie(FakeResponse):
        headers = {}

    class NoCookieOpener:
        def open(self, req, timeout=None):
            return NoCookie(b"{}")

    with pytest.raises(RuntimeError):
        qc.start_session(NoCookieOpener(), "http://x")


def test_voice_privacy_filter_summary_vs_full():
    text = (
        "민지님, 남은 환불 금액은 1,620,000원이고 연락처는 010-1234-5678, "
        "예정일은 2027년 1월 10일이에요."
    )
    masked = privacy.filter_for_speech(text, "summary")
    assert "1,620,000원" not in masked and "금액" in masked
    assert "민지님" not in masked and "고객님" in masked
    assert "010-1234-5678" not in masked and "***-****-****" in masked
    assert "2027년 1월 10일" in masked  # 날짜는 유지
    assert privacy.filter_for_speech(text, "full") == text
    assert privacy.has_sensitive_money("162만 원") and privacy.has_sensitive_money("백육십이만 원")
    assert not privacy.has_sensitive_money("오늘 브리핑이에요")
    assert privacy.redact_money("1억 2000만 원") == "금액"
