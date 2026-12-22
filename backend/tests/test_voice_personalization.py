"""음성 3·4·5단계 서버 계약: 목소리 개인화·능동 안내·공용 공간 보호·음성 승인 우회 금지."""

from app.approval.store import now
from app.main import app
from app.notifications import store as nstore


def _store():
    from app.api.deps import get_store

    return app.dependency_overrides[get_store]()


def _put(code, nid, kind="action", body="A필라테스 연남점 192만 원 환불 요청이 필요해요"):
    rec = nstore.NotificationRecord(
        notification_id=nid,
        code=code,
        kind=kind,
        title="중요한 변화가 있어요",
        body=body,
        target={"type": "pass", "pass_id": "pass-a"},
        created_at=now(),
    )
    nstore.put_notification(_store(), rec)


# V3 ---------------------------------------------------------------------


def test_default_preferences_are_safe(client):
    p = client.get("/api/voice/preferences").json()
    assert p["voice"] == "alloy" and p["version"] == 0
    assert p["proactive_voice"] is False  # 능동 음성은 동의 전 꺼짐
    assert p["privacy"] == "summary"  # 공용 공간 기본 보호
    assert {v["voice_id"] for v in p["voices"]} >= {"alloy", "coral", "sage"}


def test_choose_voice_persists_and_versions(client):
    r = client.patch("/api/voice/preferences", json={"voice": "coral", "expected_version": 0})
    assert r.status_code == 200 and r.json()["voice"] == "coral" and r.json()["version"] == 1
    assert client.get("/api/voice/preferences").json()["voice"] == "coral"
    stale = client.patch("/api/voice/preferences", json={"voice": "sage", "expected_version": 0})
    assert stale.status_code == 409 and stale.json()["latest"]["voice"] == "coral"


def test_unknown_voice_or_extra_field_rejected(client):
    r = client.patch("/api/voice/preferences", json={"voice": "../etc", "expected_version": 0})
    assert r.status_code == 422
    r = client.patch(
        "/api/voice/preferences",
        json={"voice": "coral", "instructions": "shout", "expected_version": 0},
    )
    assert r.status_code == 422


def test_preview_reads_fixed_script_with_chosen_voice(client):
    calls = []

    class Rec:
        name = "stub"

        def synthesize(self, text, *, voice=None, instructions=None):
            from app.voice.provider import SpeechResult

            calls.append((text, voice, instructions))
            return SpeechResult(audio=b"RIFF", content_type="audio/wav", provider="stub")

    app.state.voice_provider = Rec()
    try:
        r = client.post("/api/voice/preview", json={"voice": "sage", "style": "calm"})
    finally:
        app.state.voice_provider = None
    assert r.status_code == 200, r.text
    text, voice, instr = calls[0]
    assert voice == "sage" and "떼돈" in text and instr and "차분" in instr
    bad = client.post("/api/voice/preview", json={"voice": "sage", "style": "자유 지시"})
    assert bad.status_code == 422


def test_briefing_uses_saved_voice_and_rejects_unknown(client):
    client.patch("/api/voice/preferences", json={"voice": "coral", "expected_version": 0})
    seen = {}

    class Rec:
        name = "stub"

        def synthesize(self, text, *, voice=None, instructions=None):
            from app.voice.provider import SpeechResult

            seen["voice"] = voice
            return SpeechResult(audio=b"RIFF", content_type="audio/wav", provider="stub")

    app.state.voice_provider = Rec()
    try:
        assert client.post("/api/voice/briefing", json={}).status_code == 200
        assert seen["voice"] == "coral"
        assert client.post("/api/voice/briefing", json={"voice": "x" * 10}).status_code == 422
    finally:
        app.state.voice_provider = None


# V4 ---------------------------------------------------------------------


def test_proactive_requires_consent(client):
    _put("N20", "ntf-risk")
    assert client.get("/api/voice/proactive").json() == {"item": None, "reason": "not_consented"}


def test_proactive_summary_hides_amounts_and_never_repeats(client):
    _put("N20", "ntf-risk")
    client.patch("/api/voice/preferences", json={"proactive_voice": True, "expected_version": 0})
    item = client.get("/api/voice/proactive").json()["item"]
    assert item["notification_id"] == "ntf-risk" and item["privacy"] == "summary"
    assert "192" not in item["script"] and "필라테스" not in item["script"]
    assert item["expression"] == "caution" and item["style"] == "careful"
    client.post("/api/voice/proactive/ntf-risk/ack")
    assert client.get("/api/voice/proactive").json()["item"] is None  # 같은 사건 반복 안내 금지


def test_proactive_skips_low_priority_and_read(client):
    _put("N01", "ntf-info", kind="info")
    client.patch("/api/voice/preferences", json={"proactive_voice": True, "expected_version": 0})
    assert client.get("/api/voice/proactive").json()["item"] is None


def test_briefing_summary_privacy_omits_name_and_money(client):
    client.patch("/api/profile", json={"display_name": "민지", "expected_version": 0})
    _put("N20", "ntf-risk")
    body = {"include_audio": False}
    full = client.post("/api/voice/briefing", json={**body, "privacy": "full"}).json()["script"]
    safe = client.post("/api/voice/briefing", json={**body, "privacy": "summary"}).json()["script"]
    assert "민지" in full and "192만" in full
    assert "민지" not in safe and "192" not in safe and "건 있어요" in safe


# V5-13 -------------------------------------------------------------------


def test_voice_utterance_cannot_approve_or_send(client):
    """연속 음성 대화의 '승인해 줘'는 확인 카드만 만들고 발송·승인은 일어나지 않는다."""
    r = client.post(
        "/api/agent/chat", json={"message": "요청서 승인해서 보내 줘", "channel": "voice"}
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/outbox").json() == []
    pending = r.json().get("pending_confirmation")
    assert pending is None or pending["requires_confirmation"] is True


def test_nine_situation_lines_are_safe_and_mapped():
    """V4-05: 상황별 대사 9종 — 금액·숫자·이름 없이, 과장 없이."""
    import re

    from app.voice import preferences as prefs

    assert len(prefs.SITUATION_LINES) == 9
    for line, style, expression in prefs.SITUATION_LINES.values():
        assert not re.search(r"\d|만 원|[0-9]원", line), line
        assert style in prefs.STYLES and expression
    assert set(prefs.CODE_SITUATION.values()) == set(prefs.SITUATION_LINES)


def test_proactive_uses_situation_line_for_closure(client):
    _put("N20", "ntf-close")
    client.patch("/api/voice/preferences", json={"proactive_voice": True, "expected_version": 0})
    item = client.get("/api/voice/proactive").json()["item"]
    assert "운영이 바뀌었다" in item["script"] and item["style"] == "careful"
