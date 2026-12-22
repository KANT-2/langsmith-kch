"""차용 흐름의 Postgres 안정성 (TEST_DATABASE_URL이 있을 때만).

같은 세션 ID로 PgStore를 새로 만들면 '워커 재시작 뒤'와 같다. 나경님 12/21 ⑤:
- 롤백: 예상하지 못한 오류가 나면 상환 충돌·주장 기록이 반쯤 남지 않는다
- 재시작 복구: SILENT 점검 키·금액 충돌 키·'갚았다' 주장이 재시작 뒤에도 그대로 동작
- 중복 처리: 두 워커가 동시에 같은 점검·같은 접수를 해도 기록은 하나
"""

import threading
from datetime import date

import pytest

from app.loans import service as loans
from tests.test_scheduler_tick import D0, FULL

D7 = D0.replace(day=18)
MISMATCH = {
    "amount": 400_000,
    "on": date(2027, 1, 10),
    "evidence_ref": "receipt-r2",
    "principal_applied": 500_000,
    "interest_applied": 0,
}


def _new_loan(store, reminder):
    loan_id = loans.create_loan(store, dict(FULL))["loan"]["loan_id"]
    loans.set_preference(store, loan_id, reminder, None)
    return loan_id


def _deadline_reasons(store, loan_id):
    return [
        (r["case"]["decision"], r["case"]["reasons"][0])
        for r in loans.list_cases(store, loan_id)
        if r["meta"]["kind"] == "deadline"
    ]


def _repayment_cases(store, loan_id):
    return [
        (r["case"]["decision"], r["case"]["reasons"][0])
        for r in loans.list_cases(store, loan_id)
        if r["meta"]["kind"] == "repayment"
    ]


def test_silent_scan_dedupe_survives_restart(new_pg_store):
    first = new_pg_store("s-loan")
    loan_id = _new_loan(first, "off")
    loans.run_deadline_tick(first, D7)
    again = new_pg_store("s-loan")  # 워커 재시작
    _, rows = loans.run_deadline_tick(again, D7)
    assert rows == []
    assert _deadline_reasons(again, loan_id) == [("SILENT", "reminder_off")]


def test_amount_conflict_dedupe_survives_restart(new_pg_store):
    first = new_pg_store("s-loan")
    loan_id = _new_loan(first, "d3")
    got = loans.add_repayment(first, loan_id, MISMATCH)
    assert (got["case"]["case"]["decision"], got["balance"]) == ("HOLD", 1_000_000)
    again = new_pg_store("s-loan")
    got = loans.add_repayment(again, loan_id, MISMATCH)
    assert got["case"]["case"]["reasons"] == ["duplicate_event"]
    assert got["loan"]["repayments"] == [] and got["balance"] == 1_000_000
    assert sorted(_repayment_cases(again, loan_id)) == [
        ("HOLD", "evidence_conflict"),
        ("SILENT", "duplicate_event"),
    ]


def test_paid_claim_survives_restart_and_holds_on_due_day(new_pg_store):
    first = new_pg_store("s-loan")
    loan_id = _new_loan(first, "d3")
    loans.respond(first, loan_id, {"choice": "paid_claim"})
    again = new_pg_store("s-loan")
    _, rows = loans.run_deadline_tick(again, D0)
    got = [(r["case"]["decision"], r["case"]["reasons"][0]) for r in rows]
    assert got == [("HOLD", "paid_claim_unverified")]
    assert rows[0]["case"]["artifact_ids"] == []
    assert again.list_docs(loans.OUTBOX) == []


def test_unexpected_error_rolls_back_amount_conflict(new_pg_store, monkeypatch):
    store = new_pg_store("s-loan")
    loan_id = _new_loan(store, "d3")

    def boom(*a, **k):
        raise RuntimeError("판단 기록 중 오류")

    monkeypatch.setattr(loans, "_decide", boom)
    with pytest.raises(RuntimeError):
        loans.add_repayment(store, loan_id, MISMATCH)
    monkeypatch.undo()
    again = new_pg_store("s-loan")
    assert loans._state(again, loan_id)["amount_conflicts"] == {}  # 반쯤 남은 기록 없음
    got = loans.add_repayment(again, loan_id, MISMATCH)  # 그래서 다시 접수하면 HOLD 하나
    assert got["case"]["case"]["reasons"] == ["evidence_conflict"]


def _race(new_pg_store, fn):
    stores = [new_pg_store("s-loan") for _ in range(2)]
    barrier, errors = threading.Barrier(2), []

    def run(s):
        try:
            barrier.wait()
            fn(s)
        except Exception as e:  # pragma: no cover - 실패 시 보고용
            errors.append(e)

    threads = [threading.Thread(target=run, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    return stores[0]


def test_two_workers_same_tick_record_once(new_pg_store):
    loan_id = _new_loan(new_pg_store("s-loan"), "off")
    store = _race(new_pg_store, lambda s: loans.run_deadline_tick(s, D7))
    assert _deadline_reasons(store, loan_id) == [("SILENT", "reminder_off")]


def test_two_workers_same_mismatch_hold_once(new_pg_store):
    loan_id = _new_loan(new_pg_store("s-loan"), "d3")
    store = _race(new_pg_store, lambda s: loans.add_repayment(s, loan_id, MISMATCH))
    assert sorted(_repayment_cases(store, loan_id)) == [
        ("HOLD", "evidence_conflict"),
        ("SILENT", "duplicate_event"),
    ]
    assert loans.get_loan(store, loan_id).repayments == []
