"""삭제·만료된 세션 저장소에는 진행 중이던 처리도 쓰지 못한다 (AUTH-06, PG _write와 같은 규칙)."""

from app.approval.store import InMemoryStore
from app.schemas import RecordKind


def test_closed_memory_store_drops_every_write():
    st = InMemoryStore()
    st.close()
    st.record(RecordKind.NOTICE_RECEIVED, "late")
    st.put_doc("k", "d", {"a": 1})
    st.set_run("case-x", "running")
    st.set_relevant_notice("pass-a", "n1")
    st.mark_seen("pass-a", "h", "case-x")
    assert st.records == [] and st.docs == {} and st.runs == {}
    assert st.relevant_notice == {} and st.seen_hashes == {}


def test_deleted_session_gets_no_writes_from_inflight_notice():
    """공지 처리 중 세션을 지우면 이후 기록·사건이 지워진 저장소에 쌓이지 않는다."""
    import threading
    import time

    from fastapi.testclient import TestClient

    from app.api.deps import get_store
    from app.main import app
    from app.session import COOKIE, SessionCreateLimiter, SessionRegistry
    from tests.test_session import FIX

    state = app.state
    old = state.sessions, state.session_limiter, state.step_delay, state.allow_incomplete
    override = app.dependency_overrides.pop(get_store, None)
    state.sessions = SessionRegistry(FIX, 3600, 10)
    state.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    state.allow_incomplete = True
    client = TestClient(app)
    client.post("/api/session")
    reg = state.sessions
    with reg.lock:
        st = reg._resolve_locked(client.cookies.get(COOKIE))[1].store
    state.step_delay = 0.3
    try:
        body = {
            "pass_id": "pass-a",
            "body": "A필라테스 연남점은 12월 15일부로 운영을 종료합니다.",
            "channel": "manual",
        }
        t = threading.Thread(target=lambda: client.post("/api/notices", json=body))
        t.start()
        deadline = time.monotonic() + 5
        while not st.notices and time.monotonic() < deadline:
            time.sleep(0.02)
        assert client.delete("/api/session").status_code == 204
        snapshot = (len(st.records), len(st.cases), len(st.drafts), len(st.outbox), len(st.docs))
        t.join(timeout=30)
    finally:
        state.sessions, state.session_limiter, state.step_delay, state.allow_incomplete = old
        if override is not None:
            app.dependency_overrides[get_store] = override
    assert not t.is_alive()
    assert (
        len(st.records),
        len(st.cases),
        len(st.drafts),
        len(st.outbox),
        len(st.docs),
    ) == snapshot
