"""H9 환불 후속 완성 (Wave 3 / 10 S17) — 4분기·정정 정리·A12/A13·다시 요청서·PREPAY_FOLLOWUP."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.api.deps import get_store
from app.approval.store import now
from app.events.prepay_followup import check_prepay_followups
from app.events.refund_check import (
    check_refund_checks,
    expected_refund_amount,
    follow_up_detail,
    follow_up_steps,
    installment_dispute,
    is_overdue,
    refund_check_key,
)
from app.main import app
from app.passes.refund_check import get_check, list_checks, reconcile_superseded_checks
from app.scheduler import tick
from app.schemas import (
    Case,
    Decision,
    Draft,
    DraftStatus,
    OutboxItem,
    Pass,
    ReasonCode,
    RefundCheck,
    RefundCheckStatus,
    Resolution,
    ResolutionKind,
    Route,
)
from tests.test_flow import drafts, notice

KST = ZoneInfo("Asia/Seoul")
FIX = Path(__file__).parent / "fixtures"
AT = datetime(2026, 12, 1, tzinfo=KST)


def _store():
    return app.dependency_overrides[get_store]()


def make_pass(**changes) -> Pass:
    data = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    for path, value in changes.items():
        *head, last = path.split("__")
        node = data
        for k in head:
            node = node[k]
        node[last] = value
    return Pass.model_validate(data)


def make_check(expected="2026-12-25", **kw) -> RefundCheck:
    base = dict(
        case_id="case-1",
        pass_id="pass-a",
        expected_refund_on=expected,
        route=Route.BUSINESS,
        created_at=AT,
        updated_at=AT,
    )
    return RefundCheck.model_validate({**base, **kw})


def _plan(client, case_id, on="2026-12-25", **kw):
    r = client.put(f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": on, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _tick_api(client, as_of, **kw):
    r = client.post("/api/passes/refund-checks", json={"as_of": as_of, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _respond(client, case_id, response, **kw):
    return client.post(f"/api/cases/{case_id}/refund-check", json={"response": response, **kw})


def _items(client):
    r = client.get("/api/notifications")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _codes(client):
    return [i["code"] for i in _items(client)]


def _refund_inbox(client):
    return [i for i in _items(client) if i["code"] == "N28"]


def _setup_asked(client, on="2026-12-25"):
    case = notice(client)["case"]
    _plan(client, case["case_id"], on)
    out = _tick_api(client, "2026-12-26T09:00:00+09:00")
    assert out["count"] == 1
    return case


# ── 순수 규칙 ───────────────────────────────────────────────────


def test_overdue_and_amount_and_installment_dispute_rules():
    assert not is_overdue(date(2026, 12, 25), datetime(2026, 12, 25, 23, 59, tzinfo=KST))
    assert is_overdue(date(2026, 12, 25), datetime(2026, 12, 26, 0, 0, tzinfo=KST))
    p = make_pass()
    assert expected_refund_amount(p) == 1_920_000
    d = installment_dispute(p)
    assert d is not None and d.remaining_count == 4 and d.remaining_amount == 1_600_000
    assert d.next_billing_on == date(2026, 12, 25)
    assert refund_check_key(p, make_check()).endswith("|overdue")
    assert refund_check_key(p, make_check(), round_no=1).endswith("|overdue|r1")
    [event] = check_refund_checks(
        [p],
        [make_check()],
        datetime(2026, 12, 26, 9, tzinfo=KST),
        set(),
        iter(range(1, 10)).__next__,
    )
    assert event.check.case_id == "case-1" and event.event.kind == "prepay_refund_check"
    # 정정·대체된 사건은 자동 제외
    assert (
        check_refund_checks(
            [p],
            [make_check()],
            datetime(2026, 12, 26, 9, tzinfo=KST),
            set(),
            iter(range(1, 10)).__next__,
            superseded_case_ids={"case-1"},
        )
        == []
    )


def test_follow_up_steps_check_payment_method_for_installment():
    p = make_pass()
    steps = follow_up_steps(p)
    assert len(steps) == 3 and "남은 할부 4회" in steps[1] and "1372" in steps[2]
    detail, dispute = follow_up_detail(p)
    assert [x.kind for x in detail] == ["re_request", "card_installment", "consumer_agency"]
    assert [x.code for x in detail] == ["A12", "A13", "A12"]
    assert detail[0].action == "다시 요청서 준비"
    assert dispute is not None and dispute.remaining_count == 4
    # 할부 완납·다른 결제 방식은 카드사 할부 항변 대상이 아니다
    paid = make_pass(payment__installment={"months": 6, "paid_count": 6, "next_billing_on": None})
    assert installment_dispute(paid) is None
    assert "카드사에 결제 취소" in follow_up_steps(paid)[1]
    bank = make_pass(payment__method="bank_transfer", payment__installment=None)
    assert installment_dispute(bank) is None
    detail2, dispute2 = follow_up_detail(bank)
    assert detail2[1].code == "A12" and dispute2 is None
    assert "카드사에 결제 취소" in follow_up_steps(bank)[1]


# ── 예정일 기록 API ──────────────────────────────────────────────


def test_refund_plan_put_get_and_route_validation(client):
    case = notice(client)["case"]
    body = _plan(client, case["case_id"])
    assert body["expected_refund_on"] == "2026-12-25" and body["route"] == "business"
    assert body["status"] == "waiting" and body["expected_refund_amount"] == 1_920_000
    assert client.get(f"/api/cases/{case['case_id']}/refund-plan").json() == body
    assert client.get("/api/cases/nope/refund-plan").status_code == 404
    # 요청서 경로가 없는 SILENT 사건
    silent = notice(client, pass_id="pass-d")["case"]
    r = client.put(
        f"/api/cases/{silent['case_id']}/refund-plan", json={"expected_refund_on": "2026-12-25"}
    )
    assert r.status_code == 409 and r.json()["error"] == "not_refund_case"
    # 기록 전 조회
    other = notice(client, body="A필라테스 연남점 12월 20일부로 운영을 종료합니다.")["case"]
    assert client.get(f"/api/cases/{other['case_id']}/refund-plan").status_code == 404
    # 사건 경로가 아닌 route는 422
    bad = client.put(
        f"/api/cases/{case['case_id']}/refund-plan",
        json={"expected_refund_on": "2026-12-25", "route": "successor"},
    )
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_route"
    assert "business" in bad.json()["routes"]
    # 정정·대체된 사건이면 409
    fix = notice(
        client,
        body="연남점은 폐업하지 않습니다. 정상 운영합니다.",
        corrects_notice_id=case["notice_id"],
    )["case"]
    r = client.put(
        f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2026-12-30"}
    )
    assert r.status_code == 409 and r.json()["error"] == "superseded"
    assert fix["decision"] == "HOLD"


@pytest.mark.parametrize(
    "bad",
    [
        {"expected_refund_on": "12/25"},
        {"expected_refund_on": "2026-12-25", "typo": 1},
        {"expected_refund_on": "2026-12-25", "route": "nope"},
    ],
)
def test_refund_plan_body_validation(client, bad):
    case = notice(client)["case"]
    assert client.put(f"/api/cases/{case['case_id']}/refund-plan", json=bad).status_code == 422


# ── 예정일 전에 들어온 돈 · 자동 점검 없이 지난 예정일 ─────────────


def test_money_received_before_due_date_is_recorded_once(client):
    cid = notice(client)["case"]["case_id"]
    _plan(client, cid)
    early = {"at": "2026-12-22T10:00:00+09:00", "client_request_id": "early-full-1"}
    r = _respond(client, cid, "received", **early)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["received_amount"]) == ("resolved", 1_920_000)
    assert _respond(client, cid, "received", **early).json()["received_amount"] == 1_920_000
    plan = client.get(f"/api/cases/{cid}/refund-plan").json()
    assert plan["status"] == "received" and len(plan["history"]) == 1
    assert _tick_api(client, "2026-12-26T09:00:00+09:00")["count"] == 0  # 다시 묻지 않는다
    assert _refund_inbox(client) == []


def test_partial_before_due_date_still_asks_about_the_rest_on_the_due_date(client):
    cid = notice(client)["case"]["case_id"]
    _plan(client, cid)
    r = _respond(client, cid, "partial", received_amount=500_000, at="2026-12-22T10:00:00+09:00")
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["remaining_amount"]) == ("partial", 1_420_000)
    assert r.json()["next_check_on"] == "2026-12-25"
    # 약속한 날 전에는 남은 돈도 '못 받음'으로 답할 수 없다
    r = _respond(client, cid, "not_received", at="2026-12-23T10:00:00+09:00")
    assert r.status_code == 409 and r.json()["error"] == "not_due"
    assert _tick_api(client, "2026-12-25T23:00:00+09:00")["count"] == 0
    assert _tick_api(client, "2026-12-26T09:00:00+09:00")["count"] == 1
    assert _tick_api(client, "2026-12-27T09:00:00+09:00")["count"] == 0
    assert len(_refund_inbox(client)) == 1
    r = _respond(client, cid, "received", at="2026-12-26T10:00:00+09:00")
    assert r.status_code == 200 and r.json()["received_amount"] == 1_920_000


@pytest.mark.parametrize("reply", ["received", "partial", "not_received", "later"])
def test_past_due_date_accepts_every_reply_without_a_tick(client, reply):
    cid = notice(client)["case"]["case_id"]
    _plan(client, cid)
    extra = {"received_amount": 500_000} if reply == "partial" else {}
    r = _respond(client, cid, reply, at="2026-12-26T00:10:00+09:00", **extra)
    assert r.status_code == 200, r.text
    # 이미 답한 건은 뒤늦게 점검이 돌아도 곧바로 다시 묻지 않는다
    assert _tick_api(client, "2026-12-26T09:00:00+09:00")["count"] == 0


# ── 확인 요청(N28) ───────────────────────────────────────────────


def test_tick_creates_n28_only_after_expected_date_and_is_idempotent(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"])
    assert _tick_api(client, "2026-12-25T23:00:00+09:00")["count"] == 0
    assert _refund_inbox(client) == []
    for reply in ("not_received", "later"):
        r = _respond(client, case["case_id"], reply, at="2026-12-25T23:00:00+09:00")
        assert r.status_code == 409 and r.json()["error"] == "not_due"
    out = _tick_api(client, "2026-12-26T09:00:00+09:00")
    assert out["count"] == 1
    assert out["events"][0]["kind"] == "prepay_refund_check"
    assert out["events"][0]["source_ref"] == f"prepay:pass-a:refund:{case['case_id']}:2026-12-25"
    assert out["checks"] == [
        {"case_id": case["case_id"], "round": 0, "event_id": out["events"][0]["event_id"]}
    ]
    assert _tick_api(client, "2026-12-26T18:00:00+09:00")["count"] == 0  # 같은 키는 한 번만
    seen = client.get("/api/passes/refund-checks").json()
    assert len(seen["seen"]) == 1
    assert seen["seen"][0].endswith(f"refund:{case['case_id']}|2026-12-25|c1|overdue")
    assert seen["checks"][0]["status"] == "waiting" and seen["checks"][0]["checked_event_id"]
    [n28] = _refund_inbox(client)
    assert (n28["code"], n28["kind"], n28["title"]) == ("N28", "confirm", "환불 예정일이 지났어요")
    assert "A필라테스 연남점" in n28["body"]
    assert n28["target"] == {
        "type": "refund",
        "case_id": case["case_id"],
        "pass_id": "pass-a",
        "expected_refund_on": "2026-12-25",
    }
    assert "N20" in _codes(client)  # 같은 사건의 운영 종료 알림도 아직 보인다


# ── H9 4분기 ─────────────────────────────────────────────────────


def test_branch_received_resolves_cleans_n20_and_goes_silent(client):
    case = _setup_asked(client)
    r = _respond(client, case["case_id"], "received", at="2026-12-26T10:00:00+09:00")
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["settles_all"], out["silent_after"]) == (
        "received",
        "resolved",
        True,
        True,
    )
    assert out["received_amount"] == 1_920_000 and out["remaining_amount"] == 0
    assert out["responded_at"] == "2026-12-26T10:00:00+09:00"
    assert out["notifications"] == ["N30"] and out["catalog_codes"] == ["N30"]
    # 해결 기록이 이용권에 남는다
    p = next(x for x in client.get("/api/passes").json() if x["pass_id"] == "pass-a")
    res = [x for x in p["resolutions"] if x["kind"] == "refund_received"]
    assert len(res) == 1 and res[0]["settles_all"] is True and res[0]["route"] == "business"
    # 알림함: 같은 사건 N20·N28 정리, N30 완료 알림
    codes = _codes(client)
    assert "N20" not in codes and "N28" not in codes
    assert "N30" in codes
    n30 = next(i for i in _items(client) if i["code"] == "N30")
    assert n30["title"] == "제 돈이 제자리에." and "1,920,000원" in n30["body"]
    # 다시 점검해도 이벤트 0건, 이후 공지는 SILENT(already_resolved)
    assert _tick_api(client, "2027-01-05T09:00:00+09:00")["count"] == 0
    assert client.get(f"/api/cases/{case['case_id']}/refund-plan").json()["status"] == "received"
    later = notice(
        client, body="A필라테스 연남점입니다. 12월 28일부로 운영을 종료한다고 안내드립니다."
    )["case"]
    assert (later["decision"], later["reasons"]) == ("SILENT", ["already_resolved"])
    # 두 번 눌러도 같은 결과, 반대 응답·새 예정일은 409
    again = _respond(client, case["case_id"], "received")
    assert again.status_code == 200
    assert again.json()["responded_at"] == "2026-12-26T10:00:00+09:00"
    bad = _respond(client, case["case_id"], "not_received")
    assert bad.status_code == 409 and bad.json()["error"] == "already_resolved"
    replan = client.put(
        f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-01"}
    )
    assert replan.status_code == 409 and replan.json()["error"] == "already_resolved"
    assert sum(1 for i in _items(client) if i["code"] == "N30") == 1


def test_branch_partial_records_amounts_keeps_n20_and_chases_remaining(client):
    case = _setup_asked(client)
    r = _respond(
        client,
        case["case_id"],
        "partial",
        received_amount=1_000_000,
        at="2026-12-26T11:00:00+09:00",
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["settles_all"], out["silent_after"]) == (
        "partial",
        "partial",
        False,
        False,
    )
    assert out["expected_refund_amount"] == 1_920_000
    assert out["received_amount"] == 1_000_000 and out["remaining_amount"] == 920_000
    assert out["notifications"] == ["N29"]
    assert len(out["next_steps"]) == 3 and out["next_steps_detail"]
    # 이용권은 아직 해결되지 않았다 (settles_all=False)
    p = _store().get_pass("pass-a")
    assert not p.is_settled()
    partial_res = [x for x in p.resolutions if x.kind is ResolutionKind.REFUND_RECEIVED]
    assert partial_res and partial_res[-1].settles_all is False
    # N29 일부 환불 알림, N28은 빠지고 N20은 남는다 (아직 다 못 받음)
    codes = _codes(client)
    assert "N29" in codes and "N28" not in codes and "N20" in codes
    n29 = next(i for i in _items(client) if i["code"] == "N29")
    assert n29["title"] == "반가운 소식, 남은 약속."
    assert "1,000,000원" in n29["body"] and "920,000원" in n29["body"]
    # 같은 금액으로 다시 누르면 같은 결과 (중복 알림 0)
    again = _respond(client, case["case_id"], "partial", received_amount=1_000_000)
    assert again.status_code == 200 and again.json()["received_amount"] == 1_000_000
    assert sum(1 for i in _items(client) if i["code"] == "N29") == 1
    # 계약 기준보다 큰 금액은 422
    too_much = _respond(client, case["case_id"], "partial", received_amount=5_000_000)
    assert too_much.status_code == 422 and too_much.json()["error"] == "invalid_amount"

    # 남은 금액에 새 예정일 재등록 → 다시 점검 → 받으면 전체 해결
    plan = _plan(client, case["case_id"], "2027-01-10")
    assert plan["status"] == "waiting" and plan["checked_event_id"] is None
    # 최초 예상 환불액은 그대로, 누적 수령액·남은 금액도 유지 (12/21 P0 r2)
    assert plan["expected_refund_amount"] == 1_920_000
    assert plan["received_amount"] == 1_000_000 and plan["remaining_amount"] == 920_000
    assert [h["response"] for h in plan["history"]] == ["partial"]
    assert _tick_api(client, "2027-01-11T09:00:00+09:00")["count"] == 1
    assert len(_refund_inbox(client)) == 1
    done = _respond(client, case["case_id"], "received", at="2027-01-11T10:00:00+09:00")
    assert done.status_code == 200
    dout = done.json()
    assert dout["status"] == "resolved" and dout["settles_all"] is True
    assert dout["received_amount"] == 1_920_000 and dout["remaining_amount"] == 0
    assert dout["notifications"] == ["N30"]
    codes2 = _codes(client)
    assert "N20" not in codes2 and "N28" not in codes2 and "N30" in codes2


def test_branch_not_received_persists_a12_a13_allows_new_plan_and_is_idempotent(client):
    case = _setup_asked(client)
    r = _respond(client, case["case_id"], "not_received", at="2026-12-26T11:00:00+09:00")
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["silent_after"], out["settles_all"]) == (
        "not_received",
        "follow_up",
        False,
        False,
    )
    assert len(out["next_steps"]) == 3 and "남은 할부 4회" in out["next_steps"][1]
    assert [x["kind"] for x in out["next_steps_detail"]] == [
        "re_request",
        "card_installment",
        "consumer_agency",
    ]
    assert [x["code"] for x in out["next_steps_detail"]] == ["A12", "A13", "A12"]
    assert out["installment_dispute"]["remaining_count"] == 4
    assert out["installment_dispute"]["remaining_amount"] == 1_600_000
    assert out["remaining_amount"] == 1_920_000 and out["notifications"] == []
    plan = client.get(f"/api/cases/{case['case_id']}/refund-plan").json()
    assert plan["status"] == "not_received" and plan["next_steps"] == out["next_steps"]
    assert plan["responded_at"] == "2026-12-26T11:00:00+09:00"
    assert _refund_inbox(client) == []
    assert _tick_api(client, "2027-01-05T09:00:00+09:00")["count"] == 0
    # 두 번 보내도 responded_at·history가 덮이지 않는다
    again = _respond(client, case["case_id"], "not_received", at="2026-12-27T09:00:00+09:00")
    assert again.status_code == 200
    assert again.json()["responded_at"] == "2026-12-26T11:00:00+09:00"
    plan2 = client.get(f"/api/cases/{case['case_id']}/refund-plan").json()
    assert plan2["responded_at"] == "2026-12-26T11:00:00+09:00"
    assert len(plan2["history"]) == 1
    # 새 예정일 재등록 허용 (이력 보존)
    replan = _plan(client, case["case_id"], "2027-01-08")
    assert replan["status"] == "waiting" and replan["checked_event_id"] is None
    assert [h["response"] for h in replan["history"]] == ["not_received"]
    assert replan["next_steps"] == []
    assert _tick_api(client, "2027-01-09T09:00:00+09:00")["count"] == 1
    assert len(_refund_inbox(client)) == 1
    late = _respond(client, case["case_id"], "received", at="2027-01-09T12:00:00+09:00")
    assert late.status_code == 200 and late.json()["status"] == "resolved"


def test_branch_later_snoozes_three_days_then_reasks(client):
    case = _setup_asked(client)
    r = _respond(client, case["case_id"], "later", at="2026-12-26T12:00:00+09:00")
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["silent_after"]) == ("later", "snoozed", False)
    assert out["snooze_until"] == "2026-12-29"
    assert out["notifications"] == []
    assert _refund_inbox(client) == []
    plan = client.get(f"/api/cases/{case['case_id']}/refund-plan").json()
    assert plan["status"] == "later" and plan["snooze_until"] == "2026-12-29"
    # 유예 중에는 다시 묻지 않는다
    assert _tick_api(client, "2026-12-28T09:00:00+09:00")["count"] == 0
    assert _refund_inbox(client) == []
    # 3일 뒤 다시 질문 (새 라운드 키 → 새 이벤트)
    out2 = _tick_api(client, "2026-12-29T09:00:00+09:00")
    assert out2["count"] == 1
    ev = out2["events"][0]
    assert ev["source_ref"].endswith(":r1")
    assert out2["checks"][0]["round"] == 1
    plan2 = client.get(f"/api/cases/{case['case_id']}/refund-plan").json()
    assert plan2["status"] == "waiting" and plan2["reask_count"] == 1
    assert plan2["checked_on"] == "2026-12-29"
    assert len(_refund_inbox(client)) == 1
    # 같은 날 다시 돌려도 중복 없음
    assert _tick_api(client, "2026-12-29T18:00:00+09:00")["count"] == 0
    done = _respond(client, case["case_id"], "received", at="2026-12-29T10:00:00+09:00")
    assert done.status_code == 200 and done.json()["status"] == "resolved"


def test_respond_without_plan_is_409(client):
    case = notice(client)["case"]
    r = _respond(client, case["case_id"], "received")
    assert r.status_code == 409 and r.json()["error"] == "no_refund_plan"
    assert _respond(client, "nope", "received").status_code == 404


# ── 정정·대체된 사건 정리 ───────────────────────────────────────


def test_correction_removes_old_n28_and_n20_from_inbox_and_closes_check(client):
    case = _setup_asked(client)
    assert {"N20", "N28"} <= set(_codes(client))
    fix = notice(
        client,
        body="정정합니다. 연남점은 폐업하지 않습니다. 정상 운영합니다.",
        corrects_notice_id=case["notice_id"],
    )["case"]
    items = _items(client)
    codes = [i["code"] for i in items]
    # 옛 사건의 N20·N28은 알림함에서 바로 빠진다
    assert "N20" not in codes and "N28" not in codes
    # 정정 사건 N23 + 무효 초안 N26
    assert "N23" in codes and "N26" in codes
    assert all(i["target"].get("case_id") != case["case_id"] for i in items)
    # 다시 점검해도 옛 사건의 N28을 만들지 않는다
    assert _tick_api(client, "2026-12-27T09:00:00+09:00")["count"] == 0
    assert _refund_inbox(client) == []
    assert get_check(_store(), case["case_id"]).status is RefundCheckStatus.SUPERSEDED
    # 고친 사건이 환불 사건이 아니므로(HOLD) 새 확인은 없다
    assert get_check(_store(), fix["case_id"]) is None


def test_reconcile_moves_pending_check_to_successor_with_routes(client):
    case = _setup_asked(client)
    store = _store()
    successor = Case(
        case_id="case-successor",
        pass_id="pass-a",
        notice_id=case["notice_id"],
        decision=Decision.ACTION,
        reasons=[ReasonCode.CORRECTION_RECEIVED, ReasonCode.CLOSURE_WITH_REMAINING],
        summary="정정 공지로 다시 판단한 환불 사건",
        routes=[Route.BUSINESS, Route.CARD_COMPANY],
        supersedes_case_id=case["case_id"],
        created_at=now(),
    )
    with store.lock:
        store.save_case(successor)
    out = reconcile_superseded_checks(store)
    assert out == {"moved": [case["case_id"]], "closed": []}
    assert get_check(store, case["case_id"]) is None
    moved = get_check(store, "case-successor")
    assert moved is not None and moved.status is RefundCheckStatus.WAITING
    assert moved.expected_refund_on == date(2026, 12, 25) and moved.checked_event_id is None
    assert moved.route is Route.BUSINESS
    # 옛 사건 N28은 숨고, 새 사건이 예정일을 지나면 새 N28이 만들어진다
    assert _refund_inbox(client) == []
    tick_out = _tick_api(client, "2026-12-27T09:00:00+09:00")
    assert tick_out["count"] == 1
    assert tick_out["checks"][0]["case_id"] == "case-successor"
    [n28] = _refund_inbox(client)
    assert n28["target"]["case_id"] == "case-successor"


# ── 다시 요청서 준비 (A12 · H4) ─────────────────────────────────


def _send_business_draft(client, case_id, body_text=None):
    d = drafts(client, case_id)["business"]
    if body_text is not None:
        r = client.put(f"/api/drafts/{d['draft_id']}", json={"body": body_text})
        assert r.status_code == 201, r.text
        d = r.json()
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def test_re_request_changes_only_date_to_today_and_prepares_n25(client):
    case = notice(client)["case"]
    sent = _send_business_draft(
        client,
        case["case_id"],
        "2026-12-14 기준으로 계약 해지를 요청드립니다. 남은 수업을 환급해 주세요.",
    )
    assert sent["status"] == "mock_sent"
    store = _store()
    old_dt = datetime(2026, 12, 14, 10, 0, tzinfo=KST)
    with store.lock:
        d = store.get_draft(sent["draft_id"])
        store.save_draft(d.model_copy(update={"created_at": old_dt}))
        item = store.list_outbox()[0]
        store.outbox[item.draft_id] = item.model_copy(update={"saved_at": old_dt})
    r = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert r.status_code == 201, r.text
    new = r.json()
    today = now().astimezone(KST).date()
    assert new["draft_id"] != sent["draft_id"]
    assert new["status"] == "pending_approval"
    assert new["supersedes_draft_id"] == sent["draft_id"]
    assert new["route"] == sent["route"] and new["title"] == sent["title"]
    assert today.isoformat() in new["body"]
    assert "2026-12-14" not in new["body"]
    assert "남은 수업을 환급해 주세요." in new["body"]
    # 옛 요청서는 발송 기록 그대로 남는다
    assert store.get_draft(sent["draft_id"]).status is DraftStatus.MOCK_SENT
    assert new["draft_id"] in client.get(f"/api/cases/{case['case_id']}").json()["draft_ids"]
    recs = client.get("/api/records", params={"case_id": case["case_id"]}).json()
    assert any("다시 요청서 준비" in x["message"] for x in recs)
    # N25 요청서 초안 준비 알림
    n25 = next(i for i in _items(client) if i["code"] == "N25")
    assert n25["title"] == "요청서 초안을 준비했어요"
    assert n25["target"]["draft_id"] == new["draft_id"]
    # 아직 승인 전이면 다시 준비 불가
    dup = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert dup.status_code == 409 and dup.json()["error"] == "pending_draft"
    assert dup.json()["draft_id"] == new["draft_id"]
    # 승인하면 N25는 끝난다
    ok = client.post(f"/api/drafts/{new['draft_id']}/approve")
    assert ok.status_code == 200, ok.text
    assert "N25" not in _codes(client)


def test_re_request_requires_sent_draft_and_appends_date_when_body_has_none(client):
    case = notice(client)["case"]
    r = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert r.status_code == 409 and r.json()["error"] == "no_sent_draft"
    sent = _send_business_draft(client, case["case_id"])  # 규칙 문장(날짜 없음)
    assert sent["status"] == "mock_sent"
    out = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert out.status_code == 201, out.text
    today = now().astimezone(KST).date().isoformat()
    assert f"요청일: {today}" in out.json()["body"]
    assert client.post("/api/cases/nope/re-request").status_code == 404


def test_re_request_before_first_approval_guides_to_pending_draft(client):
    """첫 요청서가 승인 전이면 409 no_sent_draft + 다음 행동(승인·발송) 안내가 명확해야 한다."""
    case = notice(client)["case"]
    all_drafts = client.get(f"/api/cases/{case['case_id']}/drafts").json()
    pending_first = next(d for d in all_drafts if d["status"] == "pending_approval")
    before_drafts = all_drafts
    before_outbox = client.get("/api/outbox").json()
    r = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "no_sent_draft"
    assert "먼저" in body["detail"] and "보내" in body["detail"]
    assert body["pending_draft_id"] == pending_first["draft_id"]
    assert body["next_action"] == {
        "type": "approve_draft",
        "label": "요청서 확인하고 보내기",
        "draft_id": pending_first["draft_id"],
        "href": f"/cases/{case['case_id']}",
    }
    # 막힌 요청은 아무것도 바꾸지 않는다
    assert client.get(f"/api/cases/{case['case_id']}/drafts").json() == before_drafts
    assert client.get("/api/outbox").json() == before_outbox
    # 화면이 가리킨 초안을 승인해 보내면 그 뒤에는 다시 요청서 준비가 된다
    ok = client.post(f"/api/drafts/{pending_first['draft_id']}/approve")
    assert ok.status_code == 200, ok.text
    out = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert out.status_code == 201, out.text
    assert out.json()["supersedes_draft_id"] == pending_first["draft_id"]


def test_re_request_without_any_pending_or_sent_draft_guides_to_prepare(client):
    case = notice(client)["case"]
    for d in client.get(f"/api/cases/{case['case_id']}/drafts").json():
        if d["status"] == "pending_approval":
            assert client.post(f"/api/drafts/{d['draft_id']}/reject").status_code == 200
    r = client.post(f"/api/cases/{case['case_id']}/re-request")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "no_sent_draft"
    assert "먼저" in body["detail"] and "준비" in body["detail"]
    assert "pending_draft_id" not in body
    assert body["next_action"] == {
        "type": "prepare_draft",
        "label": "사건에서 요청서 준비하기",
        "href": f"/cases/{case['case_id']}",
    }


def test_shift_body_date_handles_iso_dotted_korean_and_month_day():
    from app.api.refunds import shift_body_date

    old, new = date(2026, 12, 14), date(2027, 1, 5)
    body = "2026-12-14 요청 / 2026.12.14 사본 / 2026년 12월 14일 기준 / 12월 14일 안내"
    out, changed = shift_body_date(body, old, new)
    assert changed is True
    assert "2027-01-05" in out and "2027.01.05" in out
    assert "2027년 1월 5일" in out and "1월 5일" in out
    assert "2026" not in out and "12월" not in out
    untouched, changed2 = shift_body_date("2026-12-15 다른 날짜", old, new)
    assert changed2 is False and untouched == "2026-12-15 다른 날짜"


# ── PREPAY_FOLLOWUP (7일 미답변) → N27 ─────────────────────────


def test_prepay_followup_after_7_days_emits_n27_once(client):
    case = notice(client)["case"]
    sent = _send_business_draft(client, case["case_id"])
    store = _store()
    base = now()
    # 모의 발송만으로는 실제 점검에서 재확인하지 않는다 (#49 모의·실제 발송 구분)
    assert tick.tick_store(store, as_of=base + timedelta(days=8))["prepay_followup_events"] == 0
    # 사용자가 직접 보냈다고 기록해야 실제 발송으로 본다
    r = client.post(f"/api/drafts/{sent['draft_id']}/sent", json={"sent_at": base.isoformat()})
    assert r.status_code == 200, r.text
    # 7일 전이면 이벤트 없음
    assert tick.tick_store(store, as_of=base + timedelta(days=1))["prepay_followup_events"] == 0
    rep = tick.tick_store(store, as_of=base + timedelta(days=8))
    assert rep["prepay_followup_events"] == 1
    events = [b for _, _, b in store.list_docs(tick.EVENTS) if b.get("kind") == "prepay_followup"]
    assert len(events) == 1 and sent["draft_id"] in events[0]["source_ref"]
    n27 = [i for i in _items(client) if i["code"] == "N27"]
    assert len(n27) == 1
    assert n27[0]["title"] == "가게 답변이 아직 없어요"
    assert n27[0]["target"]["draft_id"] == sent["draft_id"]
    assert n27[0]["target"]["case_id"] == case["case_id"]
    # 같은 날 다시 돌려도 중복 0건
    again = tick.tick_store(store, as_of=base + timedelta(days=8))
    assert again["prepay_followup_events"] == 0
    assert sum(1 for i in _items(client) if i["code"] == "N27") == 1


def test_prepay_followup_card_draft_says_card_company_not_store(client):
    """센터·카드사 요청서를 둘 다 보내면 N27도 받는 곳이 달라야 해요.

    둘 다 '가게'면 같은 알림이 두 번 뜬 것처럼 보여요.
    """
    case = notice(client)["case"]
    ds = drafts(client, case["case_id"])
    store = _store()
    base = now()
    sent = {}
    for route in ("business", "card_company"):
        r = client.post(f"/api/drafts/{ds[route]['draft_id']}/approve")
        assert r.status_code == 200, r.text
        sent[route] = r.json()["draft_id"]
        r = client.post(f"/api/drafts/{sent[route]}/sent", json={"sent_at": base.isoformat()})
        assert r.status_code == 200, r.text
    assert tick.tick_store(store, as_of=base + timedelta(days=8))["prepay_followup_events"] == 2
    by_draft = {i["target"]["draft_id"]: i for i in _items(client) if i["code"] == "N27"}
    assert by_draft[sent["business"]]["title"] == "가게 답변이 아직 없어요"
    assert by_draft[sent["card_company"]]["title"] == "카드사 답변이 아직 없어요"
    card_body = by_draft[sent["card_company"]]["body"]
    assert card_body.startswith("카드사에 보낸 A필라테스 연남점 요청서")


def test_prepay_followup_pure_rules_skip_answered_or_superseded():
    p = make_pass()
    d = {
        "draft_id": "draft-1",
        "case_id": "case-1",
        "route": "business",
        "title": "t",
        "body": "b",
        "status": "mock_sent",
        "snapshot": {
            "notice_hash": "h",
            "latest_notice_id": "n",
            "contract_version": 1,
            "pass_hash": "p",
        },
        "created_at": AT,
    }
    draft = Draft.model_validate(d)
    case = Case(
        case_id="case-1",
        pass_id="pass-a",
        notice_id="n1",
        decision=Decision.ACTION,
        reasons=[ReasonCode.CLOSURE_WITH_REMAINING],
        summary="s",
        created_at=AT,
    )
    outbox = [OutboxItem(outbox_id="o1", draft_id="draft-1", route="business", saved_at=AT)]
    as_of = AT + timedelta(days=8)
    seq = iter(range(1, 100)).__next__
    # 실제 점검에서는 모의 발송함만으로 재확인하지 않는다 (#49 모의·실제 발송 구분)
    assert check_prepay_followups([p], [case], [draft], outbox, as_of, set(), seq) == []
    ev = check_prepay_followups(
        [p], [case], [draft], outbox, as_of, set(), seq, now=lambda: AT, replay_id="S17-F"
    )
    assert len(ev) == 1 and ev[0].kind == "prepay_followup"
    # 답변(해결 기록)이 발송 뒤 생기면 재확인하지 않는다
    answered_pass = p.model_copy(
        update={
            "resolutions": [
                Resolution(
                    kind=ResolutionKind.REFUND_RECEIVED,
                    route=Route.BUSINESS,
                    settles_all=True,
                    recorded_at=AT + timedelta(days=2),
                )
            ]
        }
    )
    assert (
        check_prepay_followups(
            [answered_pass],
            [case],
            [draft],
            outbox,
            as_of,
            set(),
            seq,
            now=lambda: AT,
            replay_id="S17-F",
        )
        == []
    )
    # 정정으로 대체된 사건·요청서도 재확인하지 않는다
    assert (
        check_prepay_followups(
            [p],
            [case],
            [draft],
            outbox,
            as_of,
            set(),
            seq,
            answered_case_ids={"case-1"},
            now=lambda: AT,
            replay_id="S17-F",
        )
        == []
    )
    superseded_draft = draft.model_copy(update={"status": DraftStatus.INVALIDATED})
    assert (
        check_prepay_followups(
            [p],
            [case],
            [superseded_draft],
            outbox,
            as_of,
            set(),
            seq,
            now=lambda: AT,
            replay_id="S17-F",
        )
        == []
    )


def test_re_request_then_followup_flow_keeps_check_documents_consistent(client):
    case = _setup_asked(client)
    store = _store()
    assert len(list_checks(store)) == 1
    assert get_check(store, case["case_id"]).expected_refund_on == date(2026, 12, 25)
