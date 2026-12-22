"""운영 보안 검증 ④ Render 운영 환경변수·HTTPS·CORS·배포 설정 (가짜 비밀값, 배포·네트워크 없음).

render.yaml을 읽어 Render가 넣을 환경변수 그대로 Settings를 만들고 validate_deployment()를 돌린다.
"""

import json
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.config import ROOT_DIR, Settings, get_settings
from app.main import app

RENDER = yaml.safe_load((ROOT_DIR / "render.yaml").read_text(encoding="utf-8"))
SERVICE = RENDER["services"][0]
ENV = {e["key"]: e for e in SERVICE["envVars"]}
SECRETS = (
    "OPENAI_API_KEY",
    "LANGSMITH_API_KEY",
    "DATABASE_URL",
    "GOOGLE_OAUTH_CLIENT_ID",
    "GOOGLE_OAUTH_CLIENT_SECRET",
    "APP_BASE_URL",
    "CONNECTOR_TOKEN_KEY",
    "INTERNAL_TICK_TOKEN",
    "VAPID_PRIVATE_KEY",
)
# 대시보드에 넣는다고 가정한 가짜 값 (실제 키 아님)
FAKE_DASHBOARD = {
    "DATABASE_URL": "postgresql://fake.invalid/db",
    "GOOGLE_OAUTH_CLIENT_ID": "fake-client.apps.googleusercontent.com",
    "GOOGLE_OAUTH_CLIENT_SECRET": "fake-oauth-secret-" + "s" * 20,
    "APP_BASE_URL": "https://yaksokssi-api.example.org",
    "CONNECTOR_TOKEN_KEY": "fake-connector-key-" + "k" * 20,
    "INTERNAL_TICK_TOKEN": "fake-tick-token-" + "t" * 20,
}


def test_render_secrets_are_dashboard_only():
    for key in SECRETS:
        assert key in ENV, key
        assert ENV[key].get("sync") is False and "value" not in ENV[key], key
    # 비밀처럼 보이는 키가 값과 함께 커밋되지 않았다
    for key, e in ENV.items():
        words = ("SECRET", "_TOKEN", "PRIVATE", "API_KEY", "PASSWORD")
        if any(w in key for w in words) and not key.endswith("_PER_HOUR"):
            assert "value" not in e, key


def test_render_service_security_defaults():
    assert SERVICE["healthCheckPath"] == "/health"
    assert SERVICE["branch"] == "main"
    v = {k: str(e.get("value")) for k, e in ENV.items() if "value" in e}
    assert v["PRODUCTION_MODE"] == "true"
    assert v["SESSION_COOKIE_SECURE"] == "true"
    assert v["SESSION_COOKIE_SAMESITE"] in ("lax", "strict")
    assert v["AUTH_PROVIDER"] == "google"
    assert v["ALLOW_INCOMPLETE_APPROVAL"] == "false"
    assert v["LANGSMITH_TRACING"] == "false"
    origins = json.loads(v["CORS_ORIGINS"])
    assert "*" not in origins and all("*" not in o for o in origins)


def _render_env(monkeypatch, **override) -> Settings:
    for key, e in ENV.items():
        monkeypatch.delenv(key, raising=False)
        if "value" in e:
            monkeypatch.setenv(key, str(e["value"]))
    for key, value in {**FAKE_DASHBOARD, **override}.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_render_env_with_dashboard_secrets_passes_validation(monkeypatch):
    cfg = _render_env(monkeypatch)
    cfg.validate_deployment()
    assert cfg.production_mode and cfg.session_cookie_secure
    assert cfg.app_base_url.startswith("https://")


@pytest.mark.parametrize(
    "override",
    [
        {"DATABASE_URL": None},  # 메모리로 조용히 켜지지 않는다
        {"DATABASE_URL": "  "},
        {"GOOGLE_OAUTH_CLIENT_ID": None},
        {"GOOGLE_OAUTH_CLIENT_SECRET": None},
        {"CONNECTOR_TOKEN_KEY": None},
        {"CONNECTOR_TOKEN_KEY": "too-short"},
        {"CONNECTOR_TOKEN_KEY": FAKE_DASHBOARD["GOOGLE_OAUTH_CLIENT_SECRET"]},
        {"APP_BASE_URL": None},
        {"APP_BASE_URL": "http://yaksokssi-api.example.org"},
        {"APP_BASE_URL": "https://yaksokssi-api.example.org/api"},
        {"SESSION_COOKIE_SECURE": "false"},
        {"AUTH_PROVIDER": "stub"},
        {"CORS_ORIGINS": '["*"]'},
        {"CORS_ORIGINS": '["null"]'},
        {"CORS_ORIGINS": '["https://*.vercel.app"]'},
        {"CORS_ORIGINS": '["https://app.example.org/path"]'},
        {"SESSION_COOKIE_SAMESITE": "none", "CORS_ORIGINS": '["http://localhost:3000"]'},
        {"ALLOW_INCOMPLETE_APPROVAL": "true"},
    ],
    ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items()),
)
def test_render_env_missing_or_unsafe_value_fails_startup(monkeypatch, override):
    cfg = _render_env(monkeypatch, **override)
    with pytest.raises(RuntimeError):
        cfg.validate_deployment()


def test_cross_site_cookie_mode_with_https_origin_is_allowed(monkeypatch):
    cfg = _render_env(
        monkeypatch,
        SESSION_COOKIE_SAMESITE="none",
        CORS_ORIGINS='["https://yaksokssi.example.org"]',
    )
    cfg.validate_deployment()


def test_wildcard_cors_with_credentials_would_reflect_any_origin():
    """왜 '*'를 막는지: Starlette는 '*' + 쿠키 요청이면 보낸 Origin을 그대로 허용해 준다."""
    demo = FastAPI()
    demo.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    demo.get("/x")(lambda: {"ok": True})
    r = TestClient(demo).get(
        "/x", headers={"Origin": "https://evil.example", "Cookie": "kch_session=v"}
    )
    assert r.headers["access-control-allow-origin"] == "https://evil.example"
    assert r.headers["access-control-allow-credentials"] == "true"


def test_live_app_cors_rejects_unknown_origin():
    allowed = get_settings().cors_origins[0]
    c = TestClient(app)
    pre = {"Access-Control-Request-Method": "POST"}
    evil = c.options("/api/session", headers={"Origin": "https://evil.example", **pre})
    assert "access-control-allow-origin" not in evil.headers
    ok = c.options("/api/session", headers={"Origin": allowed, **pre})
    assert ok.headers["access-control-allow-origin"] == allowed
    assert ok.headers["access-control-allow-credentials"] == "true"


def test_health_exposes_no_secret_values(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-fake-health-check-000")
    monkeypatch.setattr(s, "langsmith_api_key", "ls-fake-health-check-000")
    body = TestClient(app).get("/health")
    assert body.status_code == 200 and body.json()["status"] == "ok"
    assert "fake-health-check" not in body.text
    assert set(body.json()) == {
        "status",
        "openai_configured",
        "langsmith_tracing",
        "scheduler_enabled",
    }


def test_internal_tick_requires_token_on_https(monkeypatch):
    s = get_settings()
    c = TestClient(app)
    monkeypatch.setattr(s, "session_cookie_secure", True)
    monkeypatch.setattr(s, "internal_tick_token", "")
    monkeypatch.delattr(app.state, "internal_tick_token", raising=False)
    assert c.post("/api/internal/tick", json={}).status_code == 503  # 토큰 미설정: 닫힘
    monkeypatch.setattr(app.state, "internal_tick_token", "fake-tick-" + "t" * 20, raising=False)
    assert c.post("/api/internal/tick", json={}).status_code == 401
    wrong = {"X-Internal-Tick-Token": "nope"}
    assert c.post("/api/internal/tick", json={}, headers=wrong).status_code == 401
    good = {"X-Internal-Tick-Token": "fake-tick-" + "t" * 20}
    r = c.post("/api/internal/tick", json={}, headers=good)
    assert r.status_code == 200 and "executed" in r.json()


def test_docker_image_excludes_local_env_files():
    ignore = (ROOT_DIR / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "**/.env" in ignore and "**/.env.*" in ignore
    dockerfile = (Path(ROOT_DIR) / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "--reload" not in dockerfile and "--debug" not in dockerfile
