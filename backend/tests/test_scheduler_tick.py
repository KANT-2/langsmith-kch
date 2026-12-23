"""Wave 2 / 03 능동 실행 스케줄러 — tick 멱등성 · 이벤트 영속화 · Event→Notification."""

import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.loans import service as loans
from app.main import app
from app.notifications import store as nstore
from app.personal import service as personal
from app.scheduler import tick
from app.scheduler.router import route_pending
from app.scheduler.runner import TickRunner, token_allowed
from app.session import SessionRegistry
from tests.test_flow import FIX, notice, user

KST = ZoneInfo("Asia/Seoul")
D3 = datetime(2027, 1, 22, 9, 0, tzinfo=KST)
D0 = datetime(2027, 1, 25, 9, 0, tzinfo=KST)
FULL = {
    "principal": 1_000_000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "fixture-explicit-no-interest",
    "funded": True,
}


class DictRegistry:
    """list_stores만 있는 테스트용 레지스트리 (실제 레지스트리와 같은 모양)."""

    def __init__(self, pairs):
        self.pairs = list(pairs)

    def list_stores(self):
        return list(self.pairs)


def _store(**pass_changes) -> InMemoryStore:
    store = InMemoryStore()
    for p in (user("pass-a", **pass_changes), user("pass-d", usage__used_sessions=40)):
        store.save_pass(p)
    return store


def _loan(store, due_on="2027-01-25", reminder="d3"):
    loan = loans.create_loan(store, {**FULL, "due_on": due_on})["loan"]
    if reminder is not None:
        loans.set_preference(store, loan["loan_id"], reminder, None)
    return loan


def test_tick_is_idempotent_for_same_as_of():
    store = _store()
    _loan(store)
    p = store.get_pass("pass-a")
    store.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 1, 25)})}
        )
    )

    first = tick.tick_store(store, as_of=D3)
    assert first["deadlines_new"] == 1
    assert first["pass_expiry_events"] == 1
    assert first["events_new"] == 2
    # 기한 이벤트·만료 이벤트 알림 2건 + 예방 계획 재계산(PASS_EXPIRY) 알림 1건
    assert first["prevention_notifications_new"] == 1
    assert first["notifications_new"] == 3
    events_after_first = len(store.list_docs("events"))
    notes_after_first = len(store.list_docs("notification"))
    assert events_after_first == 2 and notes_after_first == 3

    second = tick.tick_store(store, as_of=D3)
    assert second["deadlines_new"] == 0 and second["pass_expiry_events"] == 0
    assert second["notice_events"] == 0 and second["events_new"] == 0
    assert second["notifications_new"] == 0
    assert len(store.list_docs("events")) == events_after_first
    assert len(store.list_docs("notification")) == notes_after_first


def test_replay_tick_is_separate_from_live_and_also_idempotent():
    store = _store()
    _loan(store)
    live = tick.tick_store(store, as_of=D3)
    replay = tick.tick_store(store, as_of=D3, replay_id="S14-A")
    assert live["events_new"] == 1 and replay["events_new"] == 1
    events = [b for _, _, b in store.list_docs("events")]
    assert {e["source_kind"] for e in events} == {"internal", "replay"}
    replay_ev = [e for e in events if e["source_kind"] == "replay"][0]
    assert replay_ev["replay_id"] == "S14-A"
    again = tick.tick_store(store, as_of=D3, replay_id="S14-A")
    assert again["events_new"] == 0 and again["notifications_new"] == 0


def test_events_are_persisted_as_envelopes_and_notifications_in_store():
    from app.schemas import EventEnvelope

    store = _store()
    _loan(store)
    tick.tick_store(store, as_of=D3)
    # 이벤트 봉투가 docs kind `events`에 EventEnvelope 모양 그대로 저장된다
    envelopes = [EventEnvelope.model_validate(b) for _, _, b in store.list_docs(tick.EVENTS)]
    assert [e.kind.value for e in envelopes] == ["deadline"]
    assert envelopes[0].sequence >= 1 and envelopes[0].owner_id == "me"
    # 알림 저장소에 기록되고 GET /api/notifications 항목 모양으로 읽힌다
    recs = nstore.list_notifications(store)
    assert [(r.code, r.kind) for r in recs] == [("N36", "action")]
    assert recs[0].source_event_id == envelopes[0].event_id
    items = nstore.list_items(store)
    assert items[0]["read"] is False
    assert nstore.mark_read(store, recs[0].notification_id) is True
    assert nstore.is_read(store, recs[0].notification_id) is True
    assert nstore.put_notification(store, recs[0]) is False  # 같은 ID는 중복 저장 안 함


def test_pass_expiry_notification_for_pass_with_expires_on():
    store = _store()
    p = store.get_pass("pass-a")
    store.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 1, 25)})}
        )
    )
    rep = tick.tick_store(store, as_of=D3)
    assert rep["pass_expiry_events"] == 1
    recs = nstore.list_notifications(store)
    # 이벤트 라우터 알림(N09) + 예방 계획 재계산이 만든 능동 예방 알림(PASS_EXPIRY)
    assert sorted((r.code, r.kind) for r in recs) == [("N09", "info"), ("PASS_EXPIRY", "action")]
    n09 = next(r for r in recs if r.code == "N09")
    assert n09.title == "우리 사이에 유효기간이 있대."
    assert "3일" in n09.body and "pass-a" in n09.target.values()
    assert n09.target == {"type": "pass", "pass_id": "pass-a"}
    # 취소된 이용권·해결된 이용권 수정본은 다시 알리지 않는다
    assert tick.tick_store(store, as_of=D3)["pass_expiry_events"] == 0


def test_pass_expiry_on_d_day_uses_n10_catalog_code():
    store = _store()
    p = store.get_pass("pass-a")
    store.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 1, 25)})}
        )
    )
    rep = tick.tick_store(store, as_of=D0)
    assert rep["pass_expiry_events"] == 1
    rec = next(r for r in nstore.list_notifications(store) if r.code == "N10")
    assert rec.code == "N10" and rec.title == "오늘이 마지막 날이에요"
    assert "오늘까지" in rec.body


def test_pass_pref_confirmed_controls_expiry_reminder_offsets():
    store = _store()
    p = store.get_pass("pass-a")
    store.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 1, 25)})}
        )
    )
    personal.set_pass_preference(store, "pass-a", {"reminder": "d3"})
    # D-3에만 알림 (기본 D-7·D-3·D-0이 아니라 사용자가 고른 D-3·D-0)
    early = tick.tick_store(store, as_of=datetime(2027, 1, 18, 9, 0, tzinfo=KST))
    assert early["pass_expiry_events"] == 0
    due = tick.tick_store(store, as_of=D3)
    assert due["pass_expiry_events"] == 1


def test_notice_scan_persists_envelope_and_router_stores_notification(client):
    store = app.state.store
    case = notice(client)["case"]
    rep = tick.tick_store(store, as_of=D3)
    assert rep["notice_events"] == 1
    stored = nstore.list_notifications(store)
    assert any(r.notification_id == f"ntf-{case['case_id']}" and r.code == "N20" for r in stored)
    # 같은 공지로 다시 tick해도 중복 이벤트·알림 0건
    again = tick.tick_store(store, as_of=D3)
    assert again["notice_events"] == 0 and again["notifications_new"] == 0
    # 기존 알림함 API에도 이중 표시 없이 한 건
    inbox = client.get("/api/notifications").json()
    assert [i["code"] for i in inbox["items"]].count("N20") == 1


def test_tick_runs_across_all_active_sessions_and_isolates_users():
    reg = SessionRegistry(fixtures_dir=FIX, ttl_s=3600, max_sessions=10)
    sid_a, store_a = reg.create()
    sid_b, store_b = reg.create()
    _loan(store_a)
    p = store_b.get_pass("pass-a")
    store_b.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 1, 25)})}
        )
    )
    report = tick.run_tick(reg, as_of=D3)
    assert report["sessions"] == 2
    assert report["events_new"] == 2 and report["notifications_new"] == 3
    a_codes = [r.code for r in nstore.list_notifications(store_a)]
    b_codes = [r.code for r in nstore.list_notifications(store_b)]
    assert a_codes == ["N36"] and sorted(b_codes) == ["N09", "PASS_EXPIRY"]
    # 세션을 골라 실행할 수 있다
    only_b = tick.run_tick(reg, as_of=D0, session_ids=[sid_b])
    assert only_b["sessions"] == 1 and only_b["details"][0]["session_id"] == sid_b
    assert sid_a != sid_b


def test_http_internal_tick_merges_stored_notifications_into_inbox(client):
    store = app.state.store
    _loan(store)
    reg = DictRegistry([("s-1", store)])
    app.state.tick_runner = TickRunner(reg)
    prev_token = app.state.internal_tick_token
    app.state.internal_tick_token = ""  # 미설정 → 로컬·테스트 허용
    try:
        r = client.post("/api/internal/tick", json={"as_of": D3.isoformat()})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["executed"] is True and body["notifications_new"] == 1
        inbox = client.get("/api/notifications").json()
        assert [i["code"] for i in inbox["items"]] == ["N36"]
        # 읽음 처리는 저장된 알림에도 same notif_read 문서로 반영
        nid = inbox["items"][0]["notification_id"]
        assert client.post(f"/api/notifications/{nid}/read").status_code == 200
        assert client.get("/api/notifications").json()["unread"] == 0
    finally:
        app.state.internal_tick_token = prev_token
        app.state.tick_runner = TickRunner(app.state.sessions)


def test_internal_tick_token_verification(client):
    store = app.state.store
    app.state.tick_runner = TickRunner(DictRegistry([("s-1", store)]))
    prev_token = app.state.internal_tick_token
    app.state.internal_tick_token = "secret-token"
    try:
        assert client.post("/api/internal/tick", json={}).status_code == 401
        assert (
            client.post(
                "/api/internal/tick", json={}, headers={"X-Internal-Tick-Token": "wrong"}
            ).status_code
            == 401
        )
        ok = client.post(
            "/api/internal/tick", json={}, headers={"X-Internal-Tick-Token": "secret-token"}
        )
        assert ok.status_code == 200 and ok.json()["executed"] is True
        alt = client.post(
            "/api/internal/tick", json={}, headers={"INTERNAL_TICK_TOKEN": "secret-token"}
        )
        assert alt.status_code == 200
    finally:
        app.state.internal_tick_token = prev_token
        app.state.tick_runner = TickRunner(app.state.sessions)


def test_token_allowed_when_unset_or_matching():
    assert token_allowed(None, "") is True
    assert token_allowed(None, "x") is False
    assert token_allowed("x", "x") is True
    assert token_allowed("y", "x") is False


def test_runner_refuses_concurrent_execution():
    started = threading.Event()
    release = threading.Event()

    class SlowRegistry:
        def list_stores(self):
            started.set()
            release.wait(timeout=3)
            return []

    runner = TickRunner(SlowRegistry())
    result = {}

    def first():
        result["first"] = runner.run_once(as_of=D3)

    t = threading.Thread(target=first)
    t.start()
    assert started.wait(timeout=3)
    assert runner.run_once(as_of=D3) == {"executed": False, "reason": "busy"}
    release.set()
    t.join(timeout=3)
    assert result["first"]["executed"] is True


def test_runner_skips_when_postgres_advisory_lock_is_held_elsewhere():
    calls = []

    class FakeConn:
        def execute(self, sql, params):
            calls.append(sql)

            class Row:
                def fetchone(self_inner):
                    return (False,)

            return Row()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class FakePool:
        def connection(self):
            return FakeConn()

    class PgLikeRegistry:
        pool = FakePool()

        def list_stores(self):
            return []

    out = TickRunner(PgLikeRegistry()).run_once(as_of=D3)
    assert out == {"executed": False, "reason": "locked_elsewhere"}
    assert any("pg_try_advisory_lock" in c for c in calls)
    assert not any("pg_advisory_unlock" in c for c in calls)


def test_runner_releases_advisory_lock_after_run():
    calls = []

    class FakeConn:
        def execute(self, sql, params):
            calls.append(sql)

            class Row:
                def fetchone(self_inner):
                    return (True,)

            return Row()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class FakePool:
        def connection(self):
            return FakeConn()

    class PgLikeRegistry:
        pool = FakePool()

        def list_stores(self):
            return []

    out = TickRunner(PgLikeRegistry()).run_once(as_of=D3)
    assert out["executed"] is True
    assert any("pg_advisory_unlock" in c for c in calls)


def test_route_pending_is_idempotent_when_called_again():
    store = _store()
    _loan(store)
    tick.tick_store(store, as_of=D3)
    assert route_pending(store)["notifications_new"] == 0
    assert len(store.list_docs("notification")) == 1


@pytest.fixture
def isolated_client():
    store = InMemoryStore()
    for p in (user("pass-a"), user("pass-b")):
        store.save_pass(p)
    app.dependency_overrides[get_store] = lambda: store
    app.state.store, app.state.step_delay = store, 0
    try:
        with TestClient(app) as c:
            yield c, store
    finally:
        app.dependency_overrides.pop(get_store, None)


def test_client_fixture_scheduler_does_not_double_count(isolated_client, monkeypatch):
    c, store = isolated_client

    class OnlyThisStore:  # 다른 테스트가 남긴 세션(기본 데이터에 알림거리가 있다)은 돌지 않는다
        def list_stores(self):
            return [("isolated", store)]

    monkeypatch.setitem(app.state._state, "tick_runner", TickRunner(OnlyThisStore()))
    r = c.post("/api/internal/tick", json={"as_of": D3.isoformat()})
    assert r.status_code == 200
    assert r.json()["executed"] is True
    # 공지가 없고 이용권 만료도 없으면 이벤트 0건
    assert r.json()["events_new"] == 0 and r.json()["notifications_new"] == 0


def test_stored_case_notification_stays_hidden_after_rejection(client):
    from tests.test_flow import drafts

    store = app.state.store
    case = notice(client)["case"]
    tick.tick_store(store, as_of=D3)
    assert any(r.code == "N20" for r in nstore.list_notifications(store))
    assert len(client.get("/api/notifications").json()["items"]) == 1
    for d in drafts(client, case["case_id"]).values():
        client.post(f"/api/drafts/{d['draft_id']}/reject")
    # 거절하면 파생 항목이 빠지고, 저장본도 따라 숨는다 (유령 알림 0건)
    assert client.get("/api/notifications").json()["items"] == []


def test_stored_loan_notification_stays_hidden_when_reminder_turned_off(client):
    store = app.state.store
    loan_id = _loan(store)["loan_id"]
    tick.tick_store(store, as_of=D3)
    assert [i["code"] for i in client.get("/api/notifications").json()["items"]] == ["N36"]
    loans.set_preference(store, loan_id, "off", None)
    assert client.get("/api/notifications").json()["items"] == []


def test_internal_tick_refuses_without_token_on_https_deploy(client, monkeypatch):
    """https 배포(SESSION_COOKIE_SECURE=true)에서 토큰이 비면 tick을 열어 두지 않는다."""
    from app.config import get_settings

    prev_token = app.state.internal_tick_token
    app.state.internal_tick_token = ""
    monkeypatch.setattr(get_settings(), "session_cookie_secure", True)
    try:
        r = client.post("/api/internal/tick", json={})
        assert r.status_code == 503
    finally:
        app.state.internal_tick_token = prev_token
