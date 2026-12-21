"""독립 QA(1222) #89 반례 — 최신 코드에서 재현 테스트로 고정.

(1) 두 경로 초안 중 하나만 승인 → 승인 단계 완료로 넘어가면 안 됨
(2) 모두 승인, 예정일 미입력, 31일 무응답 → 다음 확인 기한(next_check_on)이 있어야 함
(3) 예상액·수령액 모두 미확인인 '받았어요' → 목표 완료 금지
"""

from datetime import timedelta

from app.approval.store import now
from app.tasks import lifecycle as lc
from tests.test_goal_lifecycle import _action_case, _goal, _step, _store


def test_partial_approval_does_not_complete_await_approval(client):
    g = _goal(client, _action_case(client)["case_id"])
    drafts = g["approval"]["draft_ids"]
    assert len(drafts) == 2
    assert client.post(f"/api/drafts/{drafts[0]}/approve").status_code in (200, 201)
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert _step(g, "await_approval")["status"] != "done"
    assert g["status"] == "waiting_approval"


def test_silent_counterparty_31_days_without_due_date_gets_next_check(client):
    g = _goal(client, _action_case(client)["case_id"])
    for did in g["approval"]["draft_ids"]:
        client.post(f"/api/drafts/{did}/approve")
    client.post(f"/api/goals/{g['goal_id']}/advance")
    lc.advance_all(_store(), as_of=now() + timedelta(days=31))
    g = client.get(f"/api/goals/{g['goal_id']}").json()
    assert g["next_check_on"] is not None, g
    assert g["status"] != "completed"


def test_received_with_unknown_amounts_is_rejected_and_goal_stays_open(client):
    """예상액(계약 금액 미상)·입력 금액 모두 없는 '받았어요'는 422, 목표는 완료되지 않는다."""
    from app.passes.refund_check import get_check, save_check
    from tests.test_goal_lifecycle import _ask_overdue, _plan_refund

    case = _action_case(client)
    g = _goal(client, case["case_id"])
    for did in g["approval"]["draft_ids"]:
        client.post(f"/api/drafts/{did}/approve")
    client.post(f"/api/goals/{g['goal_id']}/advance")
    _plan_refund(client, case["case_id"], "2027-01-10")
    _ask_overdue(client)
    store = _store()
    p = store.get_pass(case["pass_id"])
    store.save_pass(
        p.model_copy(update={"contract": p.contract.model_copy(update={"price": None})})
    )
    chk = get_check(store, case["case_id"])
    save_check(store, chk.model_copy(update={"expected_refund_amount": None}))
    r = client.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
    assert r.status_code == 422 and r.json()["error"] == "amount_required", r.text
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["status"] != "completed"
    # 금액을 직접 입력하면 사용자가 확인한 금액으로 기록된다
    ok = client.post(
        f"/api/cases/{case['case_id']}/refund-check",
        json={"response": "received", "received_amount": 1_920_000},
    )
    assert ok.status_code in (200, 201), ok.text


def test_mandatory_refund_regression_192_80_reschedule_30_reject1_82_resend(client):
    """독립 QA 필수 환불 회귀: 192만 → 80만 → 예정일 변경 → 30만 → 1원 거부 → 82만 → 재전송."""
    from tests.test_goal_lifecycle import _ask_overdue, _plan_refund

    case = _action_case(client)
    cid = case["case_id"]
    g = _goal(client, cid)
    for did in g["approval"]["draft_ids"]:
        client.post(f"/api/drafts/{did}/approve")
    client.post(f"/api/goals/{g['goal_id']}/advance")
    _plan_refund(client, cid, "2027-01-10")
    _ask_overdue(client)

    def answer(resp, amount=None, rid=None):
        body = {"response": resp}
        if amount is not None:
            body["received_amount"] = amount
        if rid:
            body["client_request_id"] = rid
        return client.post(f"/api/cases/{cid}/refund-check", json=body)

    r = answer("partial", 800_000, "req-0001-a")
    assert r.status_code in (200, 201), r.text
    first = r.json()
    expected = first.get("expected_refund_amount") or first["check"]["expected_refund_amount"]
    assert expected == 1_920_000  # 미사용 가치. 카드 잔여 원금 160만과 합산하지 않음
    _plan_refund(client, cid, "2027-02-15")  # 예정일 변경
    later = client.post("/api/passes/refund-checks", json={"as_of": "2027-02-20T09:00:00+09:00"})
    assert later.status_code == 200
    assert answer("partial", 300_000, "req-0002-b").status_code in (200, 201)
    bad = answer("received", 1, "req-0003-c")
    assert bad.status_code == 422 and bad.json()["remaining_amount"] == 820_000
    done = answer("received", 820_000, "req-0004-d")
    assert done.status_code in (200, 201), done.text
    again = answer("received", 820_000, "req-0004-d")  # 같은 요청 재전송
    assert again.status_code in (200, 201)
    from app.passes.refund_check import get_check

    chk = get_check(_store(), cid)
    assert chk.received_amount == 1_920_000 and chk.remaining_amount == 0
    assert chk.expected_refund_amount == 1_920_000
    ids = [h.request_id for h in chk.history if h.request_id]
    assert len(ids) == len(set(ids))  # 재전송이 기록을 늘리지 않음
    g = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert g["status"] == "completed"
    notes = [n["code"] for n in client.get("/api/notifications").json()["items"]]
    assert notes.count("N30") <= 1  # 전액 수령 알림 중복 없음
