"""Postgres 저장소가 지켜야 할 것 (docs/postgres-scope.md 3장). TEST_DATABASE_URL이 없으면 skip.

'재시작'은 같은 세션 ID로 PgStore를 새로 만들고 init_db를 다시 부르는 것으로 흉내 낸다
(프로세스 메모리에 있던 lock·진행 이벤트는 사라지고 DB만 남는 상태).
"""

import asyncio
import threading
from pathlib import Path

import pytest

from app.approval import service
from app.approval.pg_store import RESTART_DETAIL, PgStore, init_db
from app.approval.store import new_id, now
from app.graph import notice_graph
from app.schemas import Case, Decision, DraftStatus, Notice, ReasonCode, RecordKind
from app.session import PgSessionRegistry
from tests.test_flow import CLOSURE, CORRECTION, user

FIX = Path(__file__).parent / "fixtures"


def process(store: PgStore, body: str = CLOSURE, **kw) -> Case:
    n = Notice(
        notice_id=new_id("notice"),
        business_id="biz-a-yeonnam",
        channel="manual",
        received_at=now(),
        body=body,
        **kw,
    )
    with store.lock:
        case_id = store.accept_notice(n, "pass-a")
    asyncio.run(notice_graph.run(store, case_id, n.notice_id, "pass-a", 0))
    case = store.get_case(case_id)
    assert case is not None, store.run_status(case_id)
    return case


def restart(store: PgStore) -> PgStore:
    init_db(store.pool)
    return PgStore(store.pool, store.session_id)


@pytest.fixture
def seeded(new_pg_store) -> PgStore:
    store = new_pg_store("s-a")
    with store.lock:
        store.save_pass(user("pass-a"))
    return store


def test_same_notice_after_restart_is_ignored(seeded):
    first = process(seeded)
    assert first.decision == Decision.ACTION and first.draft_ids
    pending = {d.draft_id for d in seeded.pending_drafts_for_pass("pass-a")}

    store = restart(seeded)
    again = process(store)
    assert (again.decision, again.reasons) == (Decision.SILENT, [ReasonCode.DUPLICATE_NOTICE])
    assert {d.draft_id for d in store.pending_drafts_for_pass("pass-a")} == pending


def test_old_draft_after_correction_and_restart_is_stale(seeded):
    old = process(seeded)
    new = process(seeded, CORRECTION, corrects_notice_id=old.notice_id)
    store = restart(seeded)
    with pytest.raises(service.StaleDraft) as e:
        service.approve(store, old.draft_ids[0], allow_incomplete=True)
    assert e.value.extra["new_case_id"] == new.case_id
    assert store.list_outbox() == []


def test_changed_pass_after_restart_invalidates_on_approve(seeded):
    """승인 직전 확인에서 무효로 바꾼 것은 409를 돌려줘도 DB에 남는다."""
    draft_id = process(seeded).draft_ids[0]
    store = restart(seeded)
    with store.lock:
        p = store.get_pass("pass-a")
        p.usage.used_sessions = 9  # 그사이 한 번 더 이용
        store.save_pass(p)
    with pytest.raises(service.StaleDraft):
        service.approve(store, draft_id, allow_incomplete=True)
    assert restart(store).get_draft(draft_id).status == DraftStatus.INVALIDATED
    assert store.list_outbox() == []


def test_concurrent_approve_from_two_processes_sends_once(seeded):
    """프로세스 2개(각자 RLock)에서 동시에 눌러도 발송함 1건 (advisory lock·FOR UPDATE·UNIQUE)."""
    draft_id = process(seeded).draft_ids[0]
    other = PgStore(seeded.pool, seeded.session_id)
    results, errors = [], []

    def click(store: PgStore) -> None:
        try:
            results.append(service.approve(store, draft_id, allow_incomplete=True).status)
        except Exception as e:  # pragma: no cover - 실패 시 원인 표시
            errors.append(e)

    threads = [threading.Thread(target=click, args=(s,)) for s in [seeded, other] * 8]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and set(results) == {DraftStatus.MOCK_SENT}
    assert len(seeded.list_outbox()) == 1
    sent = [r for r in seeded.list_records() if r.kind == RecordKind.MOCK_SENT]
    assert len(sent) == 1


def test_running_case_becomes_error_on_restart(seeded):
    n = Notice(notice_id=new_id("notice"), channel="manual", received_at=now(), body=CLOSURE)
    with seeded.lock:
        case_id = seeded.accept_notice(n, "pass-a")
    assert seeded.running_for_pass("pass-a")
    store = restart(seeded)
    assert store.run_status(case_id) == ("error", RESTART_DETAIL)
    assert not store.running_for_pass("pass-a")  # 승인이 busy에 영원히 막히지 않는다


def test_sessions_do_not_see_each_other(seeded, new_pg_store):
    case = process(seeded)
    other = new_pg_store("s-b")
    with other.lock:
        other.save_pass(user("pass-a"))
    assert other.get_case(case.case_id) is None and other.get_draft(case.draft_ids[0]) is None
    assert other.list_records() == [] and other.seen_case("pass-a", "x") is None
    assert other.pending_drafts_for_pass("pass-a") == []
    again = process(other)  # 같은 공지라도 다른 세션에서는 처음
    assert again.decision == Decision.ACTION


def test_registry_survives_restart_and_drop_deletes_rows(pg_pool):
    reg = PgSessionRegistry(pg_pool, FIX, ttl_s=3600, max_sessions=10)
    sid, store = reg.create()
    case = process(store)

    after = PgSessionRegistry(pg_pool, FIX, ttl_s=3600, max_sessions=10)  # 새 프로세스
    revived = after.get(sid)
    assert revived is not None and revived is not store
    assert revived.get_case(case.case_id) == case

    assert after.drop(sid) and len(after) == 0
    with pg_pool.connection() as conn:
        for table in ("passes", "notices", "cases", "drafts", "records", "runs", "notice_dedup"):
            n = conn.execute(f"SELECT count(*) FROM {table} WHERE session_id = %s", (sid,))
            assert n.fetchone()[0] == 0, table
    assert after.get(sid) is None


def test_filled_info_survives_restart(seeded):
    """빈칸 입력(#41): 새 버전·입력값·요청서 목록이 DB에 남고, 옛 버전은 재시작 뒤에도 stale."""
    case = process(seeded)
    old_id = case.draft_ids[0]
    with seeded.lock:
        d = seeded.get_draft(old_id)
        d.missing_info, d.optional_info = ["카드 승인번호"], ["결제 영수증 사본"]
        seeded.save_draft(d)
    new = service.fill_info(seeded, old_id, [("카드 승인번호", "12345678")])

    store = restart(seeded)
    got = store.get_draft(new.draft_id)
    assert got is not None and got.supersedes_draft_id == old_id
    assert [(p.label, p.value) for p in got.provided_info] == [("카드 승인번호", "12345678")]
    assert got.missing_info == [] and got.optional_info == ["결제 영수증 사본"]
    assert store.get_draft(old_id).status == DraftStatus.SUPERSEDED
    after = store.get_case(case.case_id)
    assert new.draft_id in after.draft_ids and old_id not in after.draft_ids
    with pytest.raises(service.StaleDraft):
        service.approve(store, old_id, allow_incomplete=True)
    assert (
        service.approve(store, new.draft_id, allow_incomplete=True).status == DraftStatus.MOCK_SENT
    )
