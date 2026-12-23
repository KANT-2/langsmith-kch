"""H9 환불 예정일 경과 확인 — 예정일 기록, 확인 요청 이벤트, 응답."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.events.refund_check import (
    check_refund_checks,
    follow_up_steps,
    has_refund_received,
    is_overdue,
    refund_check_key,
)
from app.schemas import (
    Pass,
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


def _raw_pass() -> dict:
    return json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))


def make_pass(**changes) -> Pass:
    data = _raw_pass()
    for path, value in changes.items():
        *head, last = path.split("__")
        node = data
        for k in head:
            node = node[k]
        node[last] = value
    return Pass.model_validate(data)


def make_check(expected: str = "2026-12-25", **kw) -> RefundCheck:
    base = dict(
        case_id="case-1",
        pass_id="pass-a",
        expected_refund_on=expected,
        route=Route.BUSINESS,
        created_at=AT,
        updated_at=AT,
    )
    return RefundCheck.model_validate({**base, **kw})


def tick(passes, checks, as_of, seen=None, **kw) -> tuple[list, set[str]]:
    seen = set() if seen is None else seen
    seq = iter(range(1, 100))
    events = check_refund_checks(
        passes, checks, as_of, seen, lambda: next(seq), now=lambda: AT, **kw
    )
    return events, seen


# ── 순수 규칙 ─────────────────────────────────────────────────────


def test_overdue_is_strictly_after_expected_date():
    assert not is_overdue(datetime(2026, 12, 25).date(), datetime(2026, 12, 25, 23, 59, tzinfo=KST))
    assert is_overdue(datetime(2026, 12, 25).date(), datetime(2026, 12, 26, 0, 0, tzinfo=KST))


def test_event_is_created_after_expected_date():
    [e], seen = tick([make_pass()], [make_check()], datetime(2026, 12, 26, 9, tzinfo=KST))
    assert e.kind == "prepay_refund_check"
    assert e.ref.kind == "pass" and e.ref.ref_id == "pass-a" and e.owner_id == "user-a"
    assert e.source_ref == "prepay:pass-a:refund:case-1:2026-12-25"
    assert e.occurred_at == datetime(2026, 12, 26, 0, 0, tzinfo=KST)
    assert seen == {refund_check_key(make_pass(), make_check())}


def test_no_event_on_or_before_expected_date():
    events, seen = tick([make_pass()], [make_check()], datetime(2026, 12, 25, 23, tzinfo=KST))
    assert events == [] and seen == set()


def test_same_key_is_not_created_twice_and_new_date_makes_new_key():
    seen: set[str] = set()
    first, seen = tick([make_pass()], [make_check()], datetime(2026, 12, 26, 9, tzinfo=KST), seen)
    again, seen = tick([make_pass()], [make_check()], datetime(2026, 12, 27, 9, tzinfo=KST), seen)
    assert len(first) == 1 and again == []
    other, _ = tick(
        [make_pass()],
        [make_check(expected="2026-12-28")],
        datetime(2026, 12, 29, 9, tzinfo=KST),
        seen,
    )
    assert len(other) == 1


def test_received_or_in_progress_or_settled_is_skipped():
    as_of = datetime(2026, 12, 26, 9, tzinfo=KST)
    received = make_check(status=RefundCheckStatus.RECEIVED)
    not_received = make_check(status=RefundCheckStatus.NOT_RECEIVED)
    assert tick([make_pass()], [received, not_received], as_of)[0] == []
    settled = make_pass(
        resolutions=[
            {
                "kind": "refund_received",
                "route": "business",
                "settles_all": True,
                "recorded_at": AT.isoformat(),
            }
        ]
    )
    assert has_refund_received(settled) and settled.is_settled()
    assert tick([settled], [make_check()], as_of)[0] == []
    partial = make_pass(
        resolutions=[
            {"kind": "refund_received", "route": "business", "recorded_at": AT.isoformat()}
        ]
    )
    # 일부 환불 기록(settles_all=False)만 있으면 남은 금액을 계속 챙긴다 (Wave 3 계약으로 통일).
    # 전액 해결 기록이 있으면 위 settled처럼 묻지 않는다
    [e] = tick([partial], [make_check()], as_of)[0]
    assert e.kind == "prepay_refund_check"


def test_replay_event_has_replay_prefix_and_id():
    [e], seen = tick(
        [make_pass()], [make_check()], datetime(2026, 12, 26, 9, tzinfo=KST), replay_id="S17-A"
    )
    assert e.source_kind == "replay" and e.replay_id == "S17-A"
    key = refund_check_key(make_pass(), make_check(), replay_id="S17-A")
    assert key.startswith("replay:S17-A|") and key in seen


def test_naive_as_of_is_rejected():
    with pytest.raises(ValueError):
        check_refund_checks([make_pass()], [make_check()], datetime(2026, 12, 26), set(), lambda: 1)


def test_follow_up_steps_use_remaining_installment():
    steps = follow_up_steps(make_pass())
    assert len(steps) == 3
    assert "남은 할부 4회" in steps[1] and "1372" in steps[2]
    paid = make_pass(payment__installment={"months": 6, "paid_count": 6, "next_billing_on": None})
    assert "카드사에 결제 취소" in follow_up_steps(paid)[1]


# ── API ──────────────────────────────────────────────────────────


def _plan(client, case_id: str, on: str = "2026-12-25"):
    r = client.put(f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": on})
    assert r.status_code == 200, r.text
    return r.json()


def _tick_api(client, as_of: str, **kw) -> dict:
    r = client.post("/api/passes/refund-checks", json={"as_of": as_of, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _refund_inbox(client) -> list[dict]:
    return [i for i in client.get("/api/notifications").json()["items"] if i["code"] == "N28"]


def test_api_plan_put_get_and_guards(client):
    case = notice(client)["case"]
    body = _plan(client, case["case_id"])
    assert body["expected_refund_on"] == "2026-12-25"
    assert body["route"] == "business" and body["status"] == "waiting"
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


def test_api_tick_creates_n28_only_after_expected_date(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"])
    assert _tick_api(client, "2026-12-25T23:00:00+09:00")["count"] == 0
    assert _refund_inbox(client) == []
    r = client.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "not_received"})
    assert r.status_code == 409 and r.json()["error"] == "not_due"

    out = _tick_api(client, "2026-12-26T09:00:00+09:00")
    assert out["count"] == 1
    ev = out["events"][0]
    assert ev["kind"] == "prepay_refund_check"
    assert ev["source_ref"] == f"prepay:pass-a:refund:{case['case_id']}:2026-12-25"
    assert _tick_api(client, "2026-12-26T18:00:00+09:00")["count"] == 0  # 같은 키는 한 번만

    [n28] = _refund_inbox(client)
    assert (n28["kind"], n28["title"]) == ("confirm", "환불 예정일이 지났어요")
    assert "A필라테스 연남점" in n28["body"]
    assert n28["target"]["case_id"] == case["case_id"]
    assert n28["target"]["type"] == "refund"
    seen = client.get("/api/passes/refund-checks").json()["seen"]
    assert len(seen) == 1 and seen[0].endswith(f"refund:{case['case_id']}|2026-12-25|c1|overdue")


def test_api_received_resolves_and_goes_silent(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"])
    _tick_api(client, "2026-12-26T09:00:00+09:00")
    r = client.post(
        f"/api/cases/{case['case_id']}/refund-check",
        json={"response": "received", "at": "2026-12-26T10:00:00+09:00"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["silent_after"]) == ("received", "resolved", True)
    assert out["responded_at"] == "2026-12-26T10:00:00+09:00"

    # 해결 기록이 이용권에 남는다
    p = next(x for x in client.get("/api/passes").json() if x["pass_id"] == "pass-a")
    res = [x for x in p["resolutions"] if x["kind"] == "refund_received"]
    assert len(res) == 1 and res[0]["settles_all"] is True and res[0]["route"] == "business"
    # 알림함에서 빠지고, 다시 점검해도 이벤트가 없다
    assert _refund_inbox(client) == []
    assert _tick_api(client, "2027-01-05T09:00:00+09:00")["count"] == 0
    assert client.get(f"/api/cases/{case['case_id']}/refund-plan").json()["status"] == "received"
    # 이후 같은 이용권의 새 소식은 SILENT(이미 해결)
    later = notice(
        client, body="A필라테스 연남점입니다. 12월 28일부로 운영을 종료한다고 안내드립니다."
    )["case"]
    assert (later["decision"], later["reasons"]) == ("SILENT", ["already_resolved"])
    # 두 번 눌러도 같은 결과, 반대 응답은 409
    again = client.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
    assert again.status_code == 200 and again.json()["response"] == "received"
    bad = client.post(
        f"/api/cases/{case['case_id']}/refund-check", json={"response": "not_received"}
    )
    assert bad.status_code == 409 and bad.json()["error"] == "already_resolved"


def test_api_not_received_records_follow_up_steps(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"])
    _tick_api(client, "2026-12-26T09:00:00+09:00")
    r = client.post(
        f"/api/cases/{case['case_id']}/refund-check",
        json={"response": "not_received", "at": "2026-12-26T11:00:00+09:00"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["response"], out["status"], out["silent_after"]) == (
        "not_received",
        "follow_up",
        False,
    )
    assert len(out["next_steps"]) == 3 and "남은 할부 4회" in out["next_steps"][1]
    plan = client.get(f"/api/cases/{case['case_id']}/refund-plan").json()
    assert plan["status"] == "not_received" and plan["next_steps"] == out["next_steps"]
    # 응답했으니 알림은 빠지고, 같은 예정일로 다시 이벤트를 만들지 않는다
    assert _refund_inbox(client) == []
    assert _tick_api(client, "2027-01-05T09:00:00+09:00")["count"] == 0
    # 이후 실제로 받으면 'received'로 바꿀 수 있다
    late = client.post(
        f"/api/cases/{case['case_id']}/refund-check",
        json={"response": "received", "at": "2027-01-06T09:00:00+09:00"},
    )
    assert late.status_code == 200 and late.json()["status"] == "resolved"


def test_api_respond_without_plan_is_409(client):
    case = notice(client)["case"]
    r = client.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
    assert r.status_code == 409 and r.json()["error"] == "no_refund_plan"
    assert (
        client.post("/api/cases/nope/refund-check", json={"response": "received"}).status_code
        == 404
    )


def test_api_changing_plan_date_rechecks(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"], "2026-12-25")
    _tick_api(client, "2026-12-26T09:00:00+09:00")
    assert len(_refund_inbox(client)) == 1
    body = _plan(client, case["case_id"], "2027-01-10")
    assert body["checked_event_id"] is None and body["status"] == "waiting"
    assert _refund_inbox(client) == []  # 새 예정일 전에는 다시 여쭤보지 않는다
    assert _tick_api(client, "2027-01-11T09:00:00+09:00")["count"] == 1
    assert len(_refund_inbox(client)) == 1


def test_api_plan_rejected_after_answer(client):
    case = notice(client)["case"]
    _plan(client, case["case_id"])
    _tick_api(client, "2026-12-26T09:00:00+09:00")
    client.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
    r = client.put(
        f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-01"}
    )
    assert r.status_code == 409 and r.json()["error"] in ("already_answered", "already_resolved")


def test_api_drafts_sent_not_required_for_refund_check(client):
    """환불 예정일 문서만 있으면 요청서 발송 여부와 상관없이 예정일 경과를 점검한다."""
    case = notice(client)["case"]
    assert drafts(client, case["case_id"])  # 요청서는 아직 승인·발송 전
    _plan(client, case["case_id"])
    assert _tick_api(client, "2026-12-26T09:00:00+09:00")["count"] == 1


@pytest.mark.parametrize(
    "bad", [{"expected_refund_on": "12/25"}, {"expected_refund_on": "2026-12-25", "typo": 1}]
)
def test_api_plan_body_validation(client, bad):
    case = notice(client)["case"]
    r = client.put(f"/api/cases/{case['case_id']}/refund-plan", json=bad)
    assert r.status_code == 422


def test_respond_resolution_kind_is_refund_received(client):
    assert Resolution(kind=ResolutionKind.REFUND_RECEIVED, route=Route.BUSINESS, recorded_at=AT)
