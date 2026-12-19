"""저장소 밖에서는 메서드로만 읽고 쓴다 (Postgres 전환 준비, docs/postgres-scope.md ①).

필드(dict)를 직접 만지는 코드가 새로 생기면 Postgres 구현에서 빠지므로 여기서 막는다.
"""

import re
from pathlib import Path

from app.approval.store import InMemoryStore
from app.schemas import OutboxItem, Route

APP = Path(__file__).resolve().parents[1] / "app"
FIELDS = (
    "passes|notices|cases|drafts|records|outbox|events|runs"
    "|notice_seq|relevant_notice|run_pass|seen_hashes"
)
DIRECT = re.compile(rf"\bstore\.(?:{FIELDS})\b")


def test_no_direct_field_access_outside_store():
    hits = []
    for path in APP.rglob("*.py"):
        if path.name == "store.py":
            continue
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if DIRECT.search(line):
                hits.append(f"{path.relative_to(APP)}:{no}: {line.strip()}")
    assert hits == [], "저장소 메서드를 쓰세요:\n" + "\n".join(hits)


def test_add_outbox_keeps_first_item():
    """같은 요청서로 두 번 넣어도 발송함은 1건, 처음 것을 돌려준다 (S06)."""
    store = InMemoryStore()
    first = OutboxItem(outbox_id="out-1", draft_id="d1", route=Route.BUSINESS, saved_at=_now())
    again = first.model_copy(update={"outbox_id": "out-2"})
    assert store.add_outbox(first) is first
    assert store.add_outbox(again) is first
    assert [o.outbox_id for o in store.list_outbox()] == ["out-1"]


def test_missing_reads_return_none():
    store = InMemoryStore()
    assert store.get_pass("x") is None and store.get_case("x") is None
    assert store.get_draft("x") is None and store.get_notice("x") is None
    assert store.run_status("x") is None and store.relevant_notice_of("x") is None
    assert store.seen_case("x", "h") is None and store.events_of("x") == []


def _now():
    from app.approval.store import now

    return now()
