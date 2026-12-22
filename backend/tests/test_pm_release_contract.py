"""Release regressions with synthetic local sessions and no provider calls."""

import pytest

from app.config import Settings, get_settings
from tests.test_flow import notice


def test_production_configuration_requires_separate_credentials():
    cfg = Settings(
        _env_file=None,
        production_mode=True,
        database_url="postgresql://fake.invalid/db",
        session_cookie_secure=True,
        auth_provider="google",
        app_base_url="https://api.example.org",
        google_oauth_client_id="test",
        google_oauth_client_secret="a" * 32,
        connector_token_key="b" * 32,
    )
    cfg.validate_deployment()
    for bad in (
        {"auth_provider": "stub"},
        {"google_oauth_client_id": ""},
        {"google_oauth_client_secret": ""},
        {"connector_token_key": ""},
        {"connector_token_key": "a" * 32},
        {"session_cookie_secure": False},
        {"app_base_url": "http://api.example.org"},
    ):
        with pytest.raises(RuntimeError):
            cfg.model_copy(update=bad).validate_deployment()


def test_production_manual_notice_cannot_self_certify(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "production_mode", True)
    case = notice(client, channel="manual", source_trust="official")["case"]
    assert case["decision"] == "HOLD"
    assert not case["draft_ids"]


def test_unspecified_manual_notice_holds(client):
    case = notice(client, channel="manual", source_trust=None)["case"]
    assert case["decision"] == "HOLD"
    assert not case["draft_ids"]
    verified = notice(client, channel="group_chat", source_trust="official")["case"]
    assert verified["decision"] == "ACTION"
    assert verified["draft_ids"]
    assert client.get("/api/outbox").json() == []


def test_profile_and_notification_roundtrip(client):
    profile = "/api/personal/profile"
    legacy = "/api/profile"
    assert client.patch(profile, json={"default_tone": "plain"}).status_code == 200
    update = {"display_name": "민지", "expected_version": 0}
    assert client.patch(legacy, json=update).status_code == 200
    assert client.patch(legacy, json=update).status_code == 409
    assert client.get(profile).json()["display_name"] == "민지"
    assert client.get(profile).json()["default_tone"] == "plain"
    settings = "/api/notifications/settings"
    saved = client.put(settings, json={"daily_notification_limit": 0}).json()
    assert saved["daily_notification_limit"] == saved["effective"]["daily_notification_limit"] == 0
    assert client.get(profile).json()["daily_notification_limit"] == 0
    assert client.patch(profile, json={"daily_notification_limit": 3}).status_code == 200
    assert client.get(settings).json()["daily_notification_limit"] == 3
    deleted = {"display_name": None, "expected_version": 1}
    assert client.patch(legacy, json=deleted).status_code == 200
    assert client.get(profile).json()["display_name"] is None


@pytest.mark.parametrize(
    ("goal", "hint"),
    [("continue_using", "승계 조건"), ("want_to_end", "환불 조건")],
)
def test_succession_with_contract_and_confirmed_goal(client, goal, hint):
    resp = client.put("/api/passes/pass-a/preference", json={"goal": goal})
    assert resp.status_code == 200
    case = notice(
        client,
        body="정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.",
        channel="group_chat",
    )["case"]
    assert case["decision"] == "ACTION"
    assert hint in case["summary"]
    expected = {
        "continue_using": "남은 횟수와 이용 기한이 그대로 승계되는지",
        "want_to_end": "이용 종료를 선택할 수 있는지",
    }
    other = "want_to_end" if goal == "continue_using" else "continue_using"
    assert expected[goal] in case["checklist"][0]
    assert not any(expected[other] in item for item in case["checklist"])
    assert len(case["draft_ids"]) == 1
    response = client.get(f"/api/cases/{case['case_id']}/drafts")
    assert response.status_code == 200
    body = response.json()[0]["body"]
    hints = {
        "continue_using": "예약 가능 조건을 우선 확인",
        "want_to_end": "환급 조건 및 절차를 우선 확인",
    }
    assert hints[goal] in body
    assert hints[other] not in body
    expected_recommendation = {
        "continue_using": "continuation_terms",
        "want_to_end": "refund_review",
    }
    assert case["recommendation"] == expected_recommendation[goal]


def test_succession_without_confirmed_goal_stays_neutral(client):
    case = notice(
        client,
        body="정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.",
        channel="group_chat",
    )["case"]
    assert case["decision"] == "ACTION"
    assert case["recommendation"] is None
    assert "계속 이용하려면" not in case["summary"]
    assert "이용을 끝내려면" not in case["summary"]
    joined = " ".join(case["checklist"])
    assert "남은 횟수와 이용 기한이 그대로 승계되는지" not in joined
    assert "이용 종료를 선택할 수 있는지" not in joined
    assert len(case["draft_ids"]) == 1
    body = client.get(f"/api/cases/{case['case_id']}/drafts").json()[0]["body"]
    assert "예약 가능 조건을 우선 확인" not in body
    assert "환급 조건 및 절차를 우선 확인" not in body


def test_correction_preserves_old_processing_records(client):
    first = notice(
        client,
        body="안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.",
    )
    old_case = first["case"]["case_id"]
    before = client.get("/api/records", params={"case_id": old_case}).json()
    correction = notice(
        client,
        body="정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.",
        channel="manual",
        source_trust="official",
        corrects_notice_id=first["notice_id"],
    )["case"]
    assert correction["decision"] == "ACTION"
    after = client.get("/api/records", params={"case_id": old_case}).json()
    assert {r["record_id"] for r in before} <= {r["record_id"] for r in after}
    assert any(r["kind"] == "invalidated" for r in after)


def test_refund_cannot_settle_for_one_won(client):
    case = notice(client)["case"]
    path = "/api/cases/" + case["case_id"]
    plan = path + "/refund-plan"
    reply = path + "/refund-check"
    tick = "/api/passes/refund-checks"
    assert client.put(plan, json={"expected_refund_on": "2026-12-18"}).status_code == 200
    assert client.post(tick, json={"as_of": "2026-12-21T09:00:00+09:00"}).status_code == 200
    invalid = {"response": "received", "received_amount": 1}
    assert client.post(reply, json=invalid).status_code == 422
    partial = {"response": "partial", "received_amount": 800000}
    assert client.post(reply, json=partial).status_code == 200
    assert client.get(plan).json()["remaining_amount"] == 1120000
    assert client.post(reply, json=invalid).status_code == 422
    assert client.put(plan, json={"expected_refund_on": "2027-01-08"}).status_code == 200
    current = client.get(plan).json()
    row = next(x for x in client.get(tick).json()["checks"] if x["case_id"] == case["case_id"])
    assert row == current
    assert row["remaining_amount"] == 1120000
    assert row["received_amount"] == 800000
    assert row["expected_refund_on"] == "2027-01-08"
    assert any(x["expected_refund_on"] == "2026-12-18" for x in row["history"])


@pytest.mark.parametrize(
    "channel,trust",
    [
        ("group_chat", None),
        ("group_chat", "official"),
        ("sms", "official"),
        ("email", "official"),
        ("replay", "official"),
        ("status_lookup", None),
    ],
)
def test_production_public_notice_cannot_self_certify_by_channel(
    client, monkeypatch, channel, trust
):
    """운영에서 공개 경로로 들어온 공지는 채널 이름으로 공식 출처를 주장할 수 없다."""
    monkeypatch.setattr(get_settings(), "production_mode", True)
    case = notice(client, channel=channel, source_trust=trust)["case"]
    assert case["decision"] == "HOLD"
    assert not case["draft_ids"]
    assert client.get("/api/outbox").json() == []


def test_unconfigured_proxy_warns_once_without_client_ip(client, caplog):
    """프록시 신뢰 설정이 없으면 운영자에게 한 번 알리고, 클라이언트 IP는 로그에 남기지 않는다."""
    import logging

    import app.api.session as session_api

    session_api._PROXY_WARNED = False
    client.cookies.clear()
    with caplog.at_level(logging.WARNING, logger="app.api.session"):
        client.post("/api/session", headers={"x-forwarded-for": "203.0.113.77, 10.1.2.3"})
        client.cookies.clear()
        client.post("/api/session", headers={"x-forwarded-for": "198.51.100.9"})
    warned = [r.getMessage() for r in caplog.records if "proxy not trusted" in r.getMessage()]
    assert len(warned) == 1
    assert "203.0.113.77" not in warned[0] and "198.51.100.9" not in warned[0]
    assert "hops_in_header=2" in warned[0]
