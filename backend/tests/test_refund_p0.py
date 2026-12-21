"""환불 백엔드 P0 회귀 (12/21 나경님 재분배 · 여름님 재현 r1·r2·r5·r6).

- r1: 일부 환불(settles_all=False)만 받으면 업체 경로는 해결이 아니다
- r2: 최초 예상액은 새 예정일 뒤에도 그대로, 누적 수령액·남은 금액이 이어진다
- r5: '다 받았어요' 금액이 남은 금액과 1원이라도 다르면 422, 아무것도 바뀌지 않는다
- r6: 예정일 기록·예정일 경과 확인도 처리 기록에 한 번씩 남는다
- 경계값·중복 응답·동시 응답에서 금액이 두 번 반영되지 않는다
"""

import threading

import pytest

from app.api.refunds import RefundCheckIn, respond_refund_check
from tests.test_flow import notice
from tests.test_refund_wave3 import (
    _codes,
    _plan,
    _respond,
    _setup_asked,
    _store,
    _tick_api,
)

FULL = 1_920_000  # pass_user_a 계약 기준 남은 수업 금액


def _check(client, case_id):
    r = client.get(f"/api/cases/{case_id}/refund-plan")
    assert r.status_code == 200, r.text
    return r.json()


def _records(client, case_id):
    return client.get("/api/records", params={"case_id": case_id}).json()


def _snapshot(client, case_id):
    chk = _check(client, case_id)
    return (
        chk["status"],
        chk["expected_refund_amount"],
        chk["received_amount"],
        chk["remaining_amount"],
        len(chk["history"]),
        len(_records(client, case_id)),
        sorted(_codes(client)),
    )


def test_r1_partial_refund_keeps_business_route_on_new_notice(client):
    case = _setup_asked(client)
    assert _respond(client, case["case_id"], "partial", received_amount=800_000).status_code == 200
    again = notice(
        client,
        "A필라테스 연남점 안내: 12월 31일자로 폐업 처리되었습니다. "
        "남은 회원권 환불은 개별 연락드립니다.",
    )["case"]
    assert "business" in again["routes"]
    assert all(e["route"] != "business" for e in again.get("excluded_routes", []))


def test_r2_cumulative_amounts_survive_replan_until_full(client):
    cid = _setup_asked(client)["case_id"]
    first = _respond(client, cid, "partial", received_amount=800_000).json()
    assert (first["expected_refund_amount"], first["received_amount"]) == (FULL, 800_000)
    assert first["remaining_amount"] == 1_120_000

    plan = _plan(client, cid, "2027-01-10")
    assert (plan["expected_refund_amount"], plan["received_amount"]) == (FULL, 800_000)
    assert plan["remaining_amount"] == 1_120_000

    _tick_api(client, "2027-01-11T09:00:00+09:00")
    mid = _respond(client, cid, "partial", received_amount=300_000).json()
    assert (mid["expected_refund_amount"], mid["received_amount"]) == (FULL, 1_100_000)
    assert mid["remaining_amount"] == 820_000

    end = _respond(client, cid, "received").json()
    assert end["status"] == "resolved"
    assert (end["expected_refund_amount"], end["received_amount"]) == (FULL, FULL)
    assert end["remaining_amount"] == 0

    hist = [h for h in _check(client, cid)["history"] if h["response"] != "later"]
    # 회차별 수령액과 누적 수령액을 나눠 남긴다
    assert [(h["response"], h["received_amount"], h["received_total"]) for h in hist] == [
        ("partial", 800_000, 800_000),
        ("partial", 300_000, 1_100_000),
        ("received", 820_000, FULL),
    ]


@pytest.mark.parametrize("amount", [1, 1_119_999])
def test_partial_boundaries_accepted(client, amount):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    _plan(client, cid, "2027-01-10")
    _tick_api(client, "2027-01-11T09:00:00+09:00")
    out = _respond(client, cid, "partial", received_amount=amount).json()
    assert out["received_amount"] == 800_000 + amount
    assert out["remaining_amount"] == 1_120_000 - amount


@pytest.mark.parametrize(
    ("reply", "amount"),
    [
        ("partial", 1_120_000),  # 남은 금액 전부 → '다 받았어요'로
        ("partial", 1_120_001),  # 잔액 1원 초과
        ("received", 1_120_001),  # 다 받음 + 1원 (r5)
        ("received", 1_119_999),  # 전액보다 1원 부족
        ("received", 0),
    ],
)
def test_amount_mismatch_is_422_and_changes_nothing(client, reply, amount):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    before = _snapshot(client, cid)
    r = _respond(client, cid, reply, received_amount=amount)
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "invalid_amount"
    assert _snapshot(client, cid) == before
    assert not _store().get_pass("pass-a").is_settled()


def test_r5_one_won_on_first_answer_is_rejected(client):
    cid = _setup_asked(client)["case_id"]
    before = _snapshot(client, cid)
    r = _respond(client, cid, "received", received_amount=1)
    assert r.status_code == 422 and r.json()["error"] == "invalid_amount"
    assert _snapshot(client, cid) == before


def test_received_with_exact_remaining_resolves(client):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    out = _respond(client, cid, "received", received_amount=1_120_000).json()
    assert (out["status"], out["received_amount"], out["remaining_amount"]) == (
        "resolved",
        FULL,
        0,
    )


def test_double_submit_partial_counts_once(client):
    cid = _setup_asked(client)["case_id"]
    _respond(client, cid, "partial", received_amount=800_000)
    again = _respond(client, cid, "partial", received_amount=800_000).json()
    assert again["received_amount"] == 800_000 and again["remaining_amount"] == 1_120_000
    assert sum(c == "N29" for c in _codes(client)) == 1
    assert sum(h["response"] == "partial" for h in _check(client, cid)["history"]) == 1


def test_concurrent_partial_answers_count_once(client):
    cid = _setup_asked(client)["case_id"]
    store = _store()
    body = RefundCheckIn(response="partial", received_amount=800_000)
    barrier, errors = threading.Barrier(4), []

    def run():
        try:
            barrier.wait()
            respond_refund_check(cid, body, store)
        except Exception as e:  # pragma: no cover - 실패 보고용
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert errors == []
    chk = _check(client, cid)
    assert (chk["received_amount"], chk["remaining_amount"]) == (800_000, 1_120_000)
    assert sum(c == "N29" for c in _codes(client)) == 1


def test_r6_plan_and_overdue_are_recorded_once(client):
    case = notice(client)["case"]
    cid = case["case_id"]
    start = len(_records(client, cid))
    _plan(client, cid, "2026-12-25")
    _plan(client, cid, "2026-12-25")  # 같은 예정일 다시 보내기
    plan_logs = [r for r in _records(client, cid)[start:] if "예정일 기록" in r["message"]]
    assert len(plan_logs) == 1
    _tick_api(client, "2026-12-26T09:00:00+09:00")
    _tick_api(client, "2026-12-26T09:00:00+09:00")  # 같은 점검 재실행
    _tick_api(client, "2026-12-27T09:00:00+09:00")
    due_logs = [r for r in _records(client, cid) if "경과" in r["message"]]
    assert len(due_logs) == 1
    assert sum(c == "N28" for c in _codes(client)) == 1
