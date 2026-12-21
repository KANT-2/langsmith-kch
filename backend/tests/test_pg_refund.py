"""환불 응답의 Postgres 안정성 (TEST_DATABASE_URL이 있을 때만, 12/21 P0).

- 워커 재시작 뒤에도 최초 예상액·누적 수령액·남은 금액이 이어진다
- 두 워커가 같은 '일부만 받았어요'를 동시에 보내도 한 번만 반영된다
- 응답 처리 중 예상하지 못한 오류가 나면 해결 기록·금액이 반쯤 남지 않는다
"""

import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.api.refunds import RefundCheckIn, RefundPlanIn, put_refund_plan, respond_refund_check
from app.notifications import emit as notify_emit
from app.passes.refund_check import get_check, run_refund_checks
from app.schemas import ResolutionKind
from tests.test_flow import user
from tests.test_pg_store import process, restart

KST = ZoneInfo("Asia/Seoul")
FULL = 1_920_000


@pytest.fixture
def asked(new_pg_store):
    store = new_pg_store("s-refund")
    with store.lock:
        store.save_pass(user("pass-a"))
    case = process(store)
    put_refund_plan(case.case_id, RefundPlanIn(expected_refund_on=date(2026, 12, 25)), store)
    with store.lock:
        run_refund_checks(store, as_of=datetime(2026, 12, 26, 9, tzinfo=KST))
    return store, case.case_id


def _partial(amount):
    return RefundCheckIn(response="partial", received_amount=amount)


def test_cumulative_amounts_survive_worker_restart(asked):
    store, cid = asked
    respond_refund_check(cid, _partial(800_000), store)
    store = restart(store)
    put_refund_plan(cid, RefundPlanIn(expected_refund_on=date(2027, 1, 10)), store)
    with store.lock:
        run_refund_checks(store, as_of=datetime(2027, 1, 11, 9, tzinfo=KST))
    store = restart(store)
    mid = respond_refund_check(cid, _partial(300_000), store)
    assert (mid["expected_refund_amount"], mid["received_amount"]) == (FULL, 1_100_000)
    store = restart(store)
    end = respond_refund_check(cid, RefundCheckIn(response="received"), store)
    assert (end["status"], end["received_amount"], end["remaining_amount"]) == (
        "resolved",
        FULL,
        0,
    )


def test_two_workers_same_partial_counts_once(asked, new_pg_store):
    _, cid = asked
    stores = [new_pg_store("s-refund") for _ in range(2)]
    barrier, errors = threading.Barrier(2), []

    def run(s):
        try:
            barrier.wait()
            respond_refund_check(cid, _partial(800_000), s)
        except Exception as e:  # pragma: no cover - 실패 보고용
            errors.append(e)

    threads = [threading.Thread(target=run, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    chk = get_check(stores[0], cid)
    assert (chk.received_amount, chk.remaining_amount) == (800_000, 1_120_000)
    assert sum(h.response.value == "partial" for h in chk.history) == 1
    partials = [
        r
        for r in stores[0].get_pass("pass-a").resolutions
        if r.kind is ResolutionKind.REFUND_RECEIVED
    ]
    assert len(partials) == 1


def test_unexpected_error_rolls_back_partial(asked, new_pg_store, monkeypatch):
    store, cid = asked

    def boom(*a, **k):
        raise RuntimeError("알림 저장 중 오류")

    monkeypatch.setattr(notify_emit, "emit_refund_partial", boom)
    with pytest.raises(RuntimeError):
        respond_refund_check(cid, _partial(800_000), store)
    monkeypatch.undo()
    again = new_pg_store("s-refund")
    chk = get_check(again, cid)
    assert chk.status.value == "waiting" and chk.received_amount is None
    assert not any(
        r.kind is ResolutionKind.REFUND_RECEIVED for r in again.get_pass("pass-a").resolutions
    )
    out = respond_refund_check(cid, _partial(800_000), again)  # 다시 보내면 정상 반영
    assert out["received_amount"] == 800_000
