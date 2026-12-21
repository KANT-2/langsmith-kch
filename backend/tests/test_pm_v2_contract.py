"""PM 통합 후보 v2 계약 대조 (키 없음 · 규칙 모드).

- #68 환불 계약 ↔ #62·#64 화면 필드
  expected_refund_amount(최초 예상액) · received_amount(누적 수령액) · remaining_amount(최초−누적) ·
  partial 요청의 received_amount(이번 수령액) · history[].received_amount(회차별) ·
  history[].received_total(누적 수령액)
- 정정 사건 superseded 처리: 옛 사건 응답 차단, 기존 알림 재발·중복 없음
- 공지 출처 신뢰: manual + 미지정/커뮤니티 HOLD 유지, 프런트가 보내는 본문 계약
- #71 로그인 화면이 쓰는 oauth_mode와 Google 로그인 경로 연결
"""

from app.api.connectors import PROVIDERS as CONNECTOR_PROVIDERS
from app.auth import make_provider
from app.auth.provider import GoogleOAuthProvider, StubOAuthProvider
from app.config import Settings
from app.connectors.google import (
    GoogleWorkspaceProvider,
    StubWorkspaceProvider,
    make_workspace_provider,
)
from app.main import app
from app.passes.refund_check import get_check
from tests.test_flow import CLOSURE, notice
from tests.test_refund_wave3 import (
    _codes,
    _items,
    _plan,
    _refund_inbox,
    _respond,
    _setup_asked,
    _store,
    _tick_api,
)

FULL = 1_920_000


# ── #68 환불 금액 계약 ↔ #62·#64 화면 ─────────────────────────


def test_refund_screen_contract_fields_after_partial_and_replan(client):
    cid = _setup_asked(client)["case_id"]

    first = _respond(client, cid, "partial", received_amount=800_000).json()
    assert first["expected_refund_amount"] == FULL  # 최초 예상액
    assert first["received_amount"] == 800_000  # 누적 수령액
    assert first["remaining_amount"] == FULL - 800_000  # 최초 − 누적

    # 새 예정일을 적어도 최초 예상액·누적·남은 금액이 그대로 이어진다 (r2)
    plan = _plan(client, cid, "2027-01-10")
    assert plan["status"] == "waiting"
    assert (plan["expected_refund_amount"], plan["received_amount"], plan["remaining_amount"]) == (
        FULL,
        800_000,
        1_120_000,
    )

    _tick_api(client, "2027-01-11T09:00:00+09:00")
    mid = _respond(client, cid, "partial", received_amount=300_000).json()
    assert (mid["expected_refund_amount"], mid["received_amount"], mid["remaining_amount"]) == (
        FULL,
        1_100_000,
        820_000,
    )

    chk = client.get(f"/api/cases/{cid}/refund-plan").json()
    partials = [h for h in chk["history"] if h["response"] == "partial"]
    # history.received_amount = 그 회차에 받은 금액, history.received_total = 그때까지 누적
    assert [(h["received_amount"], h["received_total"]) for h in partials] == [
        (800_000, 800_000),
        (300_000, 1_100_000),
    ]

    end = _respond(client, cid, "received").json()
    assert (end["status"], end["received_amount"], end["remaining_amount"]) == (
        "resolved",
        FULL,
        0,
    )
    chk = client.get(f"/api/cases/{cid}/refund-plan").json()
    last = chk["history"][-1]
    assert (
        last["response"],
        last["received_amount"],
        last["received_total"],
        last["remaining_amount"],
    ) == ("received", 820_000, FULL, 0)


def test_refund_partial_request_is_this_round_amount_and_capped_by_remaining(client):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    # partial 요청의 received_amount는 '이번에 받은 금액'. 남은 금액(1,120,000) 이상이면 422
    assert _respond(client, cid, "partial", received_amount=1_120_000).status_code == 422
    assert _respond(client, cid, "partial", received_amount=1_120_001).status_code == 422
    out = _respond(client, cid, "partial", received_amount=300_000).json()
    assert (out["received_amount"], out["remaining_amount"]) == (1_100_000, 820_000)


def test_refund_received_amount_must_match_remaining_to_the_won(client):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    before = client.get(f"/api/cases/{cid}/refund-plan").json()
    for amount in (1, 1_119_999, 1_120_001):
        r = _respond(client, cid, "received", received_amount=amount)
        assert r.status_code == 422 and r.json()["error"] == "invalid_amount"
    after = client.get(f"/api/cases/{cid}/refund-plan").json()
    assert (after["status"], after["received_amount"], after["remaining_amount"]) == (
        before["status"],
        before["received_amount"],
        before["remaining_amount"],
    )
    ok = _respond(client, cid, "received", received_amount=1_120_000).json()
    assert (ok["status"], ok["received_amount"], ok["remaining_amount"]) == ("resolved", FULL, 0)


# ── 정정 사건 superseded · 기존 알림 재발·중복 없음 ─────────────


def test_superseded_case_blocks_answers_and_does_not_revive_or_duplicate_alerts(client):
    old = _setup_asked(client)
    assert [i["code"] for i in _refund_inbox(client)] == ["N28"]

    fix = notice(
        client,
        body="정정합니다. 연남점은 폐업하지 않습니다. 정상 운영합니다.",
        corrects_notice_id=old["notice_id"],
    )["case"]
    # 옛 사건의 N20·N28은 알림함에서 바로 빠진다
    codes = _codes(client)
    assert "N28" not in codes and "N20" not in codes
    assert all(i["target"].get("case_id") != old["case_id"] for i in _items(client))

    # 정정 직후(다음 tick 전)에도 옛 사건에는 응답·예정일을 기록할 수 없다
    assert _respond(client, old["case_id"], "received").status_code == 409
    assert _respond(client, old["case_id"], "received").json()["error"] == "superseded"
    r = client.put(
        f"/api/cases/{old['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"}
    )
    assert r.status_code == 409 and r.json()["error"] == "superseded"

    # 다시 점검해도 옛 사건 N28이 되살아나지 않고, 정정 사건은 환불 사건이 아니라 새 확인도 없다
    assert _tick_api(client, "2026-12-27T09:00:00+09:00")["count"] == 0
    assert _refund_inbox(client) == []
    assert get_check(_store(), old["case_id"]).status.value == "superseded"
    assert get_check(_store(), fix["case_id"]) is None

    # 정리 뒤에도 옛 사건 응답은 409 superseded
    assert _respond(client, old["case_id"], "not_received").status_code == 409
    # 알림 중복 없음(코드별 1건)
    assert len(codes) == len(set(codes))


# ── 공지 출처 신뢰 (프런트 NoticeForm ↔ POST /api/notices) ─────


def test_manual_notice_without_source_holds_missing_notice_source(client):
    payload = {"pass_id": "pass-a", "body": CLOSURE, "channel": "manual"}
    r = client.post("/api/notices", json=payload)
    assert r.status_code == 202, r.text
    case = client.get(r.json()["case_url"]).json()
    assert (case["decision"], case["reasons"]) == ("HOLD", ["missing_notice_source"])
    assert case["draft_ids"] == [] and case["checklist"]
    # 화면에서 고를 수 있는 커뮤니티 출처도 같은 HOLD
    community = notice(
        client, body=CLOSURE + " 커뮤니티에서 봤어요", channel="manual", source_trust="community"
    )["case"]
    assert (community["decision"], community["reasons"]) == ("HOLD", ["missing_notice_source"])


def test_manual_notice_with_selected_source_reaches_action_without_weakening_hold(client):
    # 프런트가 사용자가 고른 출처를 그대로 보내면(manual + source_trust) 서버가 그 신뢰로 판단한다
    # 출처마다 다른 이용권으로 본다. 같은 이용권에서 공식 공지 뒤에 온 공유 문자는
    # 12/21 정책 3에 따라 공식 사건을 바꾸지 않고 HOLD (tests/test_notice_policy_1221.py)
    for pass_id, trust in (("pass-a", "official"), ("pass-b", "sms")):
        case = notice(client, body=CLOSURE, pass_id=pass_id, channel="manual", source_trust=trust)[
            "case"
        ]
        assert case["decision"] == "ACTION"
        assert case["draft_ids"]
        assert client.get("/api/outbox").json() == []


def test_manual_notice_production_keeps_hold(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "production_mode", True)
    case = notice(client, channel="manual", source_trust="official")["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["missing_notice_source"])
    assert case["draft_ids"] == []


# ── #71 로그인 화면 연결: oauth_mode ↔ Google 로그인 경로 ──────


def test_login_screen_oauth_mode_matches_auth_login_route(client):
    # 키 없음: oauth_mode="stub" → 화면은 데모 모드, /api/auth/google/login은 stub으로 302
    assert client.get("/api/connectors/status").json()["oauth_mode"] == "stub"
    prev_oauth, prev_ws = app.state.oauth_provider, app.state.workspace_provider
    try:
        app.state.oauth_provider = StubOAuthProvider()
        app.state.workspace_provider = StubWorkspaceProvider()
        r = client.get("/api/auth/google/login", follow_redirects=False)
        assert r.status_code == 302
    finally:
        app.state.oauth_provider, app.state.workspace_provider = prev_oauth, prev_ws

    # 키 있음(설정 대역): oauth_mode="google" → 화면은 실제 Google 로그인으로 이동 가능
    try:
        app.state.oauth_provider = GoogleOAuthProvider("cid", "secret")
        app.state.workspace_provider = GoogleWorkspaceProvider("cid", "secret")
        assert client.get("/api/connectors/status").json()["oauth_mode"] == "google"
        r = client.get("/api/auth/google/login", follow_redirects=False)
        assert r.status_code == 302
        loc = r.headers["location"]
        assert loc.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert "code_challenge=" in loc and "code_challenge_method=S256" in loc
        assert "kch_oauth_state" in r.headers.get("set-cookie", "")
    finally:
        app.state.oauth_provider, app.state.workspace_provider = prev_oauth, prev_ws


def test_auth_provider_and_workspace_mode_agree_without_keys():
    settings = Settings(
        _env_file=None,
        auth_provider="auto",
        google_oauth_client_id="",
        google_oauth_client_secret="",
    )
    assert isinstance(make_provider(settings), StubOAuthProvider)
    assert make_workspace_provider(settings).mode == "stub"
    with_keys = settings.model_copy(
        update={"google_oauth_client_id": "cid", "google_oauth_client_secret": "secret"}
    )
    assert isinstance(make_provider(with_keys), GoogleOAuthProvider)
    assert make_workspace_provider(with_keys).mode == "google"
    # 로그인 화면은 Google만 연결할 수 있고 카카오는 서버 경로가 아직 없다
    assert CONNECTOR_PROVIDERS == ("google",)
