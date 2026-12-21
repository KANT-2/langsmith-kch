"""같은 created_at 사건 3개 → 최신은 마지막에 저장한 c3 (메모리·Postgres 같은 규칙).

나경 로컬(Windows)에서 c3 대신 c1이 5회 연속 나온 결함의 재발 방지. sleep으로 시각을 벌리지 않는다.
"""

import pytest

from app.approval.store import InMemoryStore
from tests.test_prepay_deadline import make_case


def _three(store):
    for cid in ("c1", "c2", "c3"):
        store.save_case(make_case(cid))  # 모두 같은 created_at


def test_memory_tie_breaks_to_last_saved():
    st = InMemoryStore()
    _three(st)
    assert st.latest_case_for_pass("pass-a").case_id == "c3"
    assert st.latest_case_for_pass("pass-a", exclude="c3").case_id == "c2"
    assert [c.case_id for c in st.list_cases("pass-a")] == ["c3", "c2", "c1"]


@pytest.mark.usefixtures("pg_pool")
def test_postgres_matches_memory(new_pg_store):
    st = new_pg_store("s-latest-order")
    _three(st)
    assert st.latest_case_for_pass("pass-a").case_id == "c3"
    assert st.latest_case_for_pass("pass-a", exclude="c3").case_id == "c2"
    assert [c.case_id for c in st.list_cases("pass-a")] == ["c3", "c2", "c1"]
