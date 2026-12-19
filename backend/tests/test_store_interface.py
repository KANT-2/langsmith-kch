"""저장소 밖에서는 메서드로만 읽고 쓴다 (Postgres 전환, docs/postgres-scope.md ①②).

필드(dict)를 직접 만지는 코드가 새로 생기면 Postgres 구현에서 빠지므로 여기서 막는다.
아래 메서드 계약 테스트는 InMemoryStore와 PgStore 양쪽에서 돈다
(PgStore는 TEST_DATABASE_URL이 있을 때만, 없으면 skip).
"""

import re
from datetime import timedelta
from pathlib import Path

import pytest

from app.approval.store import InMemoryStore, KeepWrites, VersionConflict, new_id, now
from app.schemas import (
    Case,
    Decision,
    Draft,
    DraftStatus,
    Notice,
    OutboxItem,
    ProgressStep,
    ReasonCode,
    RecordKind,
    Route,
    VersionSnapshot,
)
from tests.test_flow import user

APP = Path(__file__).resolve().parents[1] / "app"
FIELDS = (
    "passes|notices|cases|drafts|records|outbox|events|runs"
    "|notice_seq|relevant_notice|run_pass|seen_hashes|docs"
)
DIRECT = re.compile(rf"\bstore\.(?:{FIELDS})\b")
SNAP = VersionSnapshot(notice_hash="h", latest_notice_id="n", contract_version=1, pass_hash="p")


def test_no_direct_field_access_outside_store():
    hits = []
    for path in APP.rglob("*.py"):
        if path.name in ("store.py", "pg_store.py"):
            continue
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if DIRECT.search(line):
                hits.append(f"{path.relative_to(APP)}:{no}: {line.strip()}")
    assert hits == [], "저장소 메서드를 쓰세요:\n" + "\n".join(hits)


@pytest.fixture(params=["memory", "pg"])
def store(request):
    if request.param == "memory":
        return InMemoryStore()
    return request.getfixturevalue("new_pg_store")()


def _notice(body: str = "운영 종료") -> Notice:
    return Notice(notice_id=new_id("notice"), channel="manual", received_at=now(), body=body)


def _case(case_id: str, notice_id: str = "n1", pass_id: str = "pass-a", **kw) -> Case:
    return Case(
        case_id=case_id,
        pass_id=pass_id,
        notice_id=notice_id,
        decision=Decision.ACTION,
        reasons=[ReasonCode.CLOSURE_WITH_REMAINING],
        summary="요약",
        created_at=now(),
        **kw,
    )


def _draft(draft_id: str, case_id: str, **kw) -> Draft:
    return Draft(
        draft_id=draft_id,
        case_id=case_id,
        route=Route.BUSINESS,
        title="제목",
        body="본문",
        snapshot=SNAP,
        created_at=now(),
        **kw,
    )


def test_add_outbox_keeps_first_item(store):
    """같은 요청서로 두 번 넣어도 발송함은 1건, 처음 것을 돌려준다 (S06)."""
    first = OutboxItem(outbox_id="out-1", draft_id="d1", route=Route.BUSINESS, saved_at=now())
    again = first.model_copy(update={"outbox_id": "out-2"})
    with store.lock:
        assert store.add_outbox(first) == first
        assert store.add_outbox(again) == first
    assert [o.outbox_id for o in store.list_outbox()] == ["out-1"]


def test_missing_reads_return_none(store):
    assert store.get_pass("x") is None and store.get_case("x") is None
    assert store.get_draft("x") is None and store.get_notice("x") is None
    assert store.run_status("x") is None and store.relevant_notice_of("x") is None
    assert store.seen_case("x", "h") is None and store.events_of("x") == []
    assert store.latest_case_for_pass("x") is None and store.successor_case("x") is None
    assert store.successor_draft("x") is None and store.case_for_notice("x", "n") is None
    assert store.list_records() == [] and store.list_outbox() == []
    assert store.is_latest_relevant("x", "n") and not store.running_for_pass("x")


def test_saved_objects_round_trip_and_keep_order(store):
    a, b = user("pass-a"), user("pass-b")
    with store.lock:
        store.save_pass(a)
        store.save_pass(b)
        a.usage.used_sessions = 9
        store.save_pass(a)  # 고쳐 저장해도 순서는 그대로
    assert [p.pass_id for p in store.list_passes()] == ["pass-a", "pass-b"]
    assert store.get_pass("pass-a").usage.used_sessions == 9
    assert store.get_pass("pass-b") == b

    n = _notice()
    with store.lock:
        case_id = store.accept_notice(n, "pass-a")
        store.save_draft(_draft("d1", case_id))
        store.save_case(_case(case_id, n.notice_id, draft_ids=["d1"]))
    assert store.get_notice(n.notice_id) == n
    assert store.run_status(case_id) == ("running", "") and store.running_for_pass("pass-a")
    assert [d.draft_id for d in store.drafts_of(store.get_case(case_id))] == ["d1"]
    assert store.case_for_notice("pass-a", n.notice_id).case_id == case_id
    with store.lock:
        store.set_run(case_id, "done")
    assert store.run_status(case_id) == ("done", "") and not store.running_for_pass("pass-a")


def test_modified_object_needs_save(store):
    """꺼낸 객체를 고친 뒤 save_*를 불러야 반영된다 (Postgres에서는 저장 호출이 필수)."""
    with store.lock:
        store.save_case(_case("c1"))
        store.save_draft(_draft("d1", "c1"))
        d = store.get_draft("d1")
        d.status = DraftStatus.INVALIDATED
        store.save_draft(d)
    assert store.get_draft("d1").status == DraftStatus.INVALIDATED
    assert store.pending_drafts_for_pass("pass-a") == []


def test_pending_drafts_and_successors(store):
    first = _case("c1")
    successor = _case("c3", supersedes_case_id="c1").model_copy(
        update={"created_at": first.created_at + timedelta(seconds=1)}
    )
    with store.lock:
        store.save_case(first)
        store.save_case(_case("c2", pass_id="pass-b"))
        store.save_case(successor)
        store.save_draft(_draft("d1", "c1"))
        store.save_draft(_draft("d2", "c2"))
        store.save_draft(_draft("d3", "c1", status=DraftStatus.SUPERSEDED))
        store.save_draft(_draft("d4", "c1", supersedes_draft_id="d3"))
    assert [d.draft_id for d in store.pending_drafts_for_pass("pass-a")] == ["d1", "d4"]
    assert store.successor_case("c1").case_id == "c3"
    assert store.successor_draft("d3").draft_id == "d4"
    assert store.latest_case_for_pass("pass-a").case_id == "c3"
    assert store.latest_case_for_pass("pass-a", exclude="c3").case_id in ("c1",)


def test_relevant_notice_follows_acceptance_order(store):
    old, new = _notice("옛 공지"), _notice("정정 공지")
    with store.lock:
        store.accept_notice(old, "pass-a")
        store.accept_notice(new, "pass-a")
        assert store.is_latest_relevant("pass-a", old.notice_id)  # 기준 공지 없음
        store.set_relevant_notice("pass-a", new.notice_id)
    assert store.relevant_notice_of("pass-a") == new.notice_id
    assert store.is_latest_relevant("pass-a", new.notice_id)
    assert not store.is_latest_relevant("pass-a", old.notice_id)


def test_seen_hash_and_records(store):
    with store.lock:
        store.mark_seen("pass-a", "hash-1", "c1")
        store.record(RecordKind.NOTICE_RECEIVED, "첫째", "c1")
        store.record(RecordKind.DECIDED, "둘째", "c2")
        store.record(RecordKind.DECIDED, "셋째")
    assert store.seen_case("pass-a", "hash-1") == "c1"
    assert store.seen_case("pass-b", "hash-1") is None
    assert [r.message for r in store.list_records()] == ["첫째", "둘째", "셋째"]
    assert [r.message for r in store.list_records("c1")] == ["첫째"]


class _Intended(LookupError, KeepWrites):
    """의도한 결과를 알리는 예외 (StaleDraft처럼)."""


def test_lock_is_reentrant_and_keeps_writes_on_intended_error(store):
    """구간 안에서 다시 잡아도 되고(RLock), KeepWrites 예외(StaleDraft 등) 전에 쓴 것은 남는다."""
    with pytest.raises(_Intended), store.lock:
        with store.lock:
            store.record(RecordKind.INVALIDATED, "무효로 바꿈")
        raise _Intended
    assert [r.message for r in store.list_records()] == ["무효로 바꿈"]


def test_unexpected_error_rolls_back_in_postgres(store, request):
    """예상하지 못한 예외는 Postgres에서 구간 전체를 되돌린다 (메모리는 트랜잭션이 없어 남음)."""
    with pytest.raises(LookupError), store.lock:
        store.record(RecordKind.DECIDED, "되돌릴 기록")
        raise LookupError
    kept = [r.message for r in store.list_records()]
    assert kept == ([] if request.node.callspec.params["store"] == "pg" else ["되돌릴 기록"])


def test_events_and_close(store):
    with store.lock:
        store.emit("c1", ProgressStep.EVENT_RECEIVED)
    assert [e.step for e in store.events_of("c1")] == [ProgressStep.EVENT_RECEIVED]
    assert not store.closed
    store.close()
    assert store.closed


def test_load_passes_reads_only_pass_files(store):
    assert store.load_passes(Path(__file__).parent / "fixtures") >= 1
    assert store.get_pass("pass-a") is not None


def test_list_cases_newest_first_and_by_pass(store):
    c1 = _case("c1", pass_id="pass-a")
    with store.lock:
        store.save_case(c1)
        store.save_case(_case("c2", pass_id="pass-b"))
        store.save_case(_case("c3", pass_id="pass-a"))
        store.save_case(c1.model_copy(update={"summary": "고침"}))  # 다시 저장해도 1건
    assert [c.case_id for c in store.list_cases()] == ["c3", "c2", "c1"]
    assert [c.case_id for c in store.list_cases("pass-a")] == ["c3", "c1"]
    assert store.list_cases("none") == []


def test_docs_version_and_order(store):
    """v1.5 범용 문서: 저장마다 version +1, 기대 version이 다르면 VersionConflict."""
    assert store.get_doc("loan", "x") is None and store.list_docs("loan") == []
    assert store.put_doc("loan", "l1", {"a": 1}, expected_version=0) == 1
    assert store.put_doc("loan", "l2", {"b": 2}) == 1
    assert store.put_doc("loan", "l1", {"a": 3}, expected_version=1) == 2
    with pytest.raises(VersionConflict) as e:
        store.put_doc("loan", "l1", {"a": 4}, expected_version=1)
    assert e.value.current == 2
    with pytest.raises(VersionConflict):
        store.put_doc("loan", "l3", {"c": 1}, expected_version=1)  # 없는 문서는 0
    assert store.get_doc("loan", "l1") == (2, {"a": 3})
    assert [(i, v) for i, v, _ in store.list_docs("loan")] == [("l1", 2), ("l2", 1)]
    assert store.list_docs("profile") == []
