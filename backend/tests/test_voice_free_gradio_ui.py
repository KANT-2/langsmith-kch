"""HF 무료 Gradio Space **실물** UI(gr.Blocks + gr.api + gr.mount_gradio_app) 계약.

- gradio 패키지가 설치돼 있을 때만 돈다(CI backend에는 없다 → 자동 skip). 무료 HF Gradio Space에는
  기본 설치되어 있다.
- 로컬에서 실제로 돌려 보는 명령(2026-12-22 검증, gradio 6.34.0):
    PYTHONPATH=backend:. python -m pytest -q --noconftest \
        backend/tests/test_voice_free_gradio_ui.py
- 확인하는 것: 마운트된 한 FastAPI 앱에서 REST(/health·/synthesize·/transcribe)와 Gradio REST
  (/gradio_api/call/{synthesize|transcribe|health} → event_id → SSE complete)가 함께 동작,
  토큰(Authorization 헤더)이 gr.api 핸들러까지 전달, 오류는 예외 대신 오류 JSON으로 돌아옴,
  ZeroGPU면 gpu_probe(무동작 핑) 버튼이 붙음.
"""

from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

gr = pytest.importorskip("gradio")

from voice_server.gradio_app import (  # noqa: E402
    MemoryGuard,
    build_gradio_ui,
    create_gradio_app,
)
from voice_server.voices import ReferenceVoiceStore  # noqa: E402

from tests._voice_server_helpers import (  # noqa: E402
    FakeOpenVoice,
    FakeStt,
    FakeTts,
    make_config,
    speech_wav,
)


def _app(tmp_path, **kw):
    gpu_probe = kw.pop("gpu_probe", None)
    cfg = make_config(tmp_path, **kw)
    return create_gradio_app(
        cfg,
        stt=FakeStt(),
        tts=FakeTts(),
        openvoice=FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        guard=MemoryGuard(env={}, torch_loader=lambda: None),
        gpu_probe=gpu_probe,
    )


def _gradio_call(client, api_name: str, data: list, *, headers: dict | None = None) -> dict:
    """Gradio REST 2단계 호출: POST /gradio_api/call/{api} → GET .../{event_id}(SSE) → JSON dict."""
    r = client.post(f"/gradio_api/call/{api_name}", json={"data": data}, headers=headers or {})
    assert r.status_code == 200, r.text
    event_id = r.json()["event_id"]
    assert event_id
    sse = client.get(f"/gradio_api/call/{api_name}/{event_id}", headers=headers or {})
    assert sse.status_code == 200, sse.text
    lines = sse.text.replace("\r\n", "\n").split("\n")
    event, data_lines = None, []
    for line in lines:
        if not line:
            continue
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    assert event == "complete", sse.text[:300]
    values = json.loads("\n".join(data_lines))
    assert isinstance(values, list) and len(values) == 1 and isinstance(values[0], str)
    return json.loads(values[0])


def test_mounted_gradio_app_serves_ui_rest_and_gradio_api_together(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        # 화면 / (Gradio UI)
        page = c.get("/")
        assert page.status_code == 200 and "gradio" in page.text.lower()
        # 마운트된 기존 REST
        assert c.get("/health").json()["status"] == "cold_start"
        # Gradio API: health
        health = _gradio_call(c, "health", [])
        assert health["transport"] == "hf-gradio-free" and health["free"]["cost_krw"] == 0
        assert health["idle_sleep"]["free_hardware_sleep_hours"] == 48
        # Gradio API: synthesize — data 순서 [text, profile, openvoice, voice]
        synth = _gradio_call(c, "synthesize", ["안녕하세요, 떼돈이에요.", "warm", "false", ""])
        assert base64.b64decode(synth["audio_base64"]).startswith(b"RIFF")
        assert synth["engine"] == "melotts" and synth["transport"] == "hf-gradio-free"
        assert synth["voice_profile"]["key"] == "warm"
        assert synth["cost"] == {"krw": 0, "paid_api_used": False}
        # Gradio API: transcribe — base64 오디오 + language
        tr = _gradio_call(
            c, "transcribe", [base64.b64encode(speech_wav(0.5)).decode("ascii"), "ko"]
        )
        assert tr["transcript"] == "안녕하세요 떼돈이에요"
        assert tr["provider"] == "voice_server_gradio" and tr["cost"]["krw"] == 0
        # 같은 앱의 REST도 그대로
        rest = c.post("/synthesize", json={"text": "안녕하세요", "profile": "calm"})
        assert rest.status_code == 200 and rest.json()["engine"] == "melotts"
        after = c.get("/health").json()
        assert after["status"] == "ready" and after["cold_start"]["models"]["tts"]["loaded"] is True


def test_gradio_api_errors_are_returned_as_error_json_not_raised(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as c:
        bad_text = _gradio_call(c, "synthesize", ["   ", "calm", "auto", ""])
        assert bad_text["error"] == "empty_text"
        bad_profile = _gradio_call(c, "synthesize", ["안녕하세요", "nope", "auto", ""])
        assert bad_profile["error"] == "unknown_profile"
        assert "allowed" in bad_profile
        bad_audio = _gradio_call(c, "transcribe", ["!!!!", "ko"])
        assert bad_audio["error"] == "invalid_audio"
        too_long = _gradio_call(c, "synthesize", ["가" * 2001, "calm", "auto", ""])
        assert too_long["error"] == "text_too_long"
        over_pydantic = _gradio_call(c, "synthesize", ["가" * 4001, "calm", "auto", ""])
        assert over_pydantic["error"] == "validation_error"


def test_gradio_api_handlers_see_bearer_token_header(tmp_path):
    cfg = make_config(tmp_path, token="s3cr3t-token-x9")
    app = create_gradio_app(
        cfg,
        stt=FakeStt(),
        tts=FakeTts(),
        openvoice=FakeOpenVoice(),
        voices=ReferenceVoiceStore(tmp_path / "refs"),
        guard=MemoryGuard(env={}, torch_loader=lambda: None),
    )
    with TestClient(app) as c:
        denied = _gradio_call(c, "synthesize", ["안녕하세요", "calm", "auto", ""])
        assert denied["error"] == "unauthorized"
        allowed = _gradio_call(
            c,
            "synthesize",
            ["안녕하세요", "calm", "auto", ""],
            headers={"Authorization": "Bearer s3cr3t-token-x9"},
        )
        assert "audio_base64" in allowed and "s3cr3t-token-x9" not in json.dumps(allowed)


def test_gpu_probe_button_is_wired_only_when_probe_given(tmp_path):
    cfg = make_config(tmp_path)
    voices = ReferenceVoiceStore(tmp_path / "refs")
    guard = MemoryGuard(env={}, torch_loader=lambda: None)
    from voice_server.gradio_app import GradioVoiceService

    svc = GradioVoiceService(
        cfg,
        stt=FakeStt(),
        tts=FakeTts(),
        openvoice=FakeOpenVoice(),
        voices=voices,
        guard=guard,
    )

    def probe() -> str:
        return "cpu-only voice ok (gpu not needed)"

    with_probe = build_gradio_ui(svc, gpu_probe=probe)
    without = build_gradio_ui(svc, gpu_probe=None)

    def labels(demo) -> list[str]:
        return [str(getattr(b, "value", "")) for b in demo.blocks.values()]

    assert any("ZeroGPU 무동작 핑" in label for label in labels(with_probe))
    assert not any("ZeroGPU 무동작 핑" in label for label in labels(without))
    assert probe() == "cpu-only voice ok (gpu not needed)"
