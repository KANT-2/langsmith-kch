"""UI API 계약(V15) 서버 계산 필드 — UI가 금액·완료 상태·다음 행동을 추측하지 않도록.

- 환불: progress_pct · next_check_on (RefundCheck)
- 상환: repayment_progress (LoanView)
- 이용권: total/used/remaining/days_left (usage-pace)
- 맡긴 일: next_action · needs_user_confirmation · progress.current_title
- 홈 우선순위: title · action_label · href (GET /api/priorities)
- 알림: priority · classification · action_label · route (GET /api/notifications)
- OCR: editable (intake upload · ocr-record)
"""

from tests.test_flow import CLOSURE, notice
from tests.test_goal_lifecycle import (
    _action_case,
    _answer,
    _ask_overdue,
    _goal,
    _plan_refund,
)  # noqa: F401
from tests.test_loans_api import _loan, _repay
from tests.test_p0b_prevention import _make_pass, _use

# ── 1. 환불 ─────────────────────────────────────────────────────────────


def test_refund_check_exposes_progress_and_next_check_on(client):
    case = _action_case(client)
    cid = case["case_id"]
    plan = client.put(
        f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2027-01-10"}
    ).json()
    assert plan["expected_refund_amount"] == 1_920_000
    assert plan["progress_pct"] is None  # 아직 받은 기록이 없음 → 0으로 채우지 않는다
    assert plan["next_check_on"] == "2027-01-10"

    _ask_overdue(client)
    got = _answer(client, cid, "partial", 300_000)
    assert got["received_amount"] == 300_000 and got["remaining_amount"] == 1_620_000
    assert got["progress_pct"] == 15  # floor(300000 / 1920000 * 100)
    assert got["next_check_on"] is None  # 새 예정일을 정하기 전에는 다음 확인일 없음
    checks = client.get("/api/passes/refund-checks").json()["checks"]
    assert next(c for c in checks if c["case_id"] == cid)["progress_pct"] == 15

    # 새 예정일을 잡아도 누적 수령액·진행률 유지, 다음 확인일 갱신
    plan2 = client.put(
        f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2027-01-20"}
    ).json()
    assert plan2["expected_refund_amount"] == 1_920_000
    assert plan2["received_amount"] == 300_000 and plan2["progress_pct"] == 15
    assert plan2["next_check_on"] == "2027-01-20"

    _ask_overdue(client)
    done = _answer(client, cid, "received")
    assert done["status"] == "resolved" and done["progress_pct"] == 100
    assert done["next_check_on"] is None and done["remaining_amount"] == 0
    fetched = client.get(f"/api/cases/{cid}/refund-plan").json()
    assert fetched["progress_pct"] == 100 and fetched["next_check_on"] is None


def test_refund_later_next_check_on_is_snooze_until(client):
    case = _action_case(client)
    cid = case["case_id"]
    _plan_refund(client, cid, "2027-01-10")
    _ask_overdue(client)
    later = _answer(client, cid, "later")
    assert later["snooze_until"] and later["next_check_on"] == later["snooze_until"]
    assert later["progress_pct"] is None


# ── 1·2. 상환 ───────────────────────────────────────────────────────────


def test_loan_view_exposes_repayment_progress(client):
    view = _loan(client)
    rp = view["repayment_progress"]
    assert rp["principal"] == 1_000_000 and rp["balance"] == 1_000_000
    assert rp["confirmed_received_amount"] == 0 and rp["confirmed_principal_paid"] == 0
    assert rp["pending_amount"] == 0 and rp["progress_pct"] == 0
    assert rp["next_check_on"] == "2027-01-25"

    after = _repay(client, view["loan"]["loan_id"], 300_000, "bank:1")
    rp = after["repayment_progress"]
    assert rp["confirmed_received_amount"] == 300_000
    assert rp["confirmed_principal_paid"] == 300_000
    assert rp["balance"] == 700_000 and rp["progress_pct"] == 30
    assert rp["next_check_on"] == "2027-01-25"


# ── 2. 이용권 ───────────────────────────────────────────────────────────


def test_usage_pace_exposes_pass_counts_and_days_left(client):
    _make_pass(client, "pace-ui")
    _use(client, "pace-ui", 2, "2026-12-01")
    _use(client, "pace-ui", 6, "2026-12-11")
    p = client.get("/api/passes/pace-ui/usage-pace?as_of=2026-12-22").json()
    assert p["total_sessions"] == 20 and p["used_sessions"] == 6
    assert p["remaining_sessions"] == 14 and p["days_left"] == 19
    assert p["expires_on"] == "2027-01-10" and p["status"] == "likely_unused"

    # 만료일이 없어도 전체/사용/남은 횟수는 서버가 계산해 준다 (남은 기간만 None)
    raw = client.get("/api/passes/pass-a").json()
    summary = client.get("/api/passes/pass-a/usage-pace?as_of=2026-12-22").json()
    total, used = raw["contract"]["total_sessions"], raw["usage"]["used_sessions"]
    assert summary["total_sessions"] == total and summary["used_sessions"] == used
    assert summary["remaining_sessions"] == total - used
    assert summary["days_left"] is None and summary["expires_on"] is None
    assert summary["status"] == "unknown" and summary["reason"] == "no_expiry_date"


# ── 3. 맡긴 일 ──────────────────────────────────────────────────────────


def test_goal_view_exposes_next_action_and_confirmation(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    assert g["status"] == "waiting_approval" and g["needs_user_confirmation"] is True
    na = g["next_action"]
    assert na["kind"] == "approve_draft" and na["draft_id"] in g["approval"]["draft_ids"]
    assert na["case_id"] == case["case_id"]
    assert na["href"] == f"/cases/{case['case_id']}"
    assert g["progress"]["current"] == "await_approval"
    assert g["progress"]["current_title"] == "민지님 승인 기다리기"

    paused = client.post(f"/api/goals/{g['goal_id']}/pause").json()
    assert paused["status"] == "paused" and paused["needs_user_confirmation"] is False
    assert paused["next_action"]["kind"] == "resume"

    resumed = client.post(f"/api/goals/{g['goal_id']}/resume").json()
    assert resumed["status"] == "waiting_approval"
    for draft_id in resumed["approval"]["draft_ids"]:
        assert client.post(f"/api/drafts/{draft_id}/approve").status_code == 200
    advanced = client.post(f"/api/goals/{g['goal_id']}/advance").json()
    assert advanced["status"] == "waiting_external"
    assert advanced["needs_user_confirmation"] is False and advanced["next_action"] is None


def test_goal_on_hold_exposes_blocker_as_next_action(client):
    r = client.post(
        "/api/notices",
        json={"pass_id": "pass-a", "body": CLOSURE, "channel": "manual"},  # 출처 미확인 → HOLD
    )
    case = client.get(r.json()["case_url"]).json()
    g = _goal(client, case["case_id"])
    assert g["status"] == "on_hold" and g["needs_user_confirmation"] is True
    na = g["next_action"]
    assert na["kind"] == "resolve_blocker" and na["step_id"] == "prepare_request"
    assert na["label"] and na["href"] == f"/goals/{g['goal_id']}"


def test_loan_goal_view_exposes_next_action_on_hold(client):
    loan = client.post("/api/loans", json={"principal": 1_000_000}).json()  # 상환일 없음
    goal = client.post("/api/loan-goals", json={"loan_id": loan["loan"]["loan_id"]}).json()
    assert goal["status"] == "on_hold" and goal["needs_user_confirmation"] is True
    na = goal["next_action"]
    assert na["kind"] == "resolve_blocker" and na["loan_id"] == loan["loan"]["loan_id"]
    assert na["href"] == f"/loans/{loan['loan']['loan_id']}" and na["label"]


# ── 5. 홈 우선순위 ───────────────────────────────────────────────────────


def test_priorities_items_expose_title_action_href_and_why(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    out = client.get("/api/priorities").json()
    row = next(x for x in out if x["id"] == g["goal_id"])
    assert row["kind"] == "pass_goal" and row["rank"] == 1
    assert row["title"] == g["title"]
    assert row["href"] == f"/goals/{g['goal_id']}"
    assert row["action_label"] == "요청서 검토하고 승인하기"
    assert row["needs_user_confirmation"] is True
    assert "승인이 필요해요" in row["why"]  # 선택 이유(서버 계산)


# ── 6. 알림 ─────────────────────────────────────────────────────────────


def test_notification_items_expose_priority_action_and_route(client):
    case = notice(client)["case"]
    got = client.get("/api/notifications").json()
    item = next(i for i in got["items"] if i["code"] == "N20")
    assert item["priority"] == "P0" and item["classification"] == "risk"
    assert item["action_label"] == "운영 종료 공지 확인하고 요청서 검토하기"
    assert item["route"] == f"/cases/{case['case_id']}"
    assert item["target"] == {"type": "case", "case_id": case["case_id"], "pass_id": "pass-a"}


# ── 8. OCR ──────────────────────────────────────────────────────────────


def test_ocr_intake_and_record_expose_editable(client):
    text = (
        "업체명: D필라테스\n총 횟수: 15회\n계약일: 2026-12-05\n결제방식: 현금\n"
        "납부 금액: 300,000원\n결제일: 2026-12-05\n제3조 (환불) 7일 이내 환급.\n"
    )
    up = client.post(
        "/api/passes/intake/uploads",
        files={"file": ("short.pdf", text.encode(), "application/pdf")},
    )
    assert up.status_code == 201, up.text
    intake = up.json()
    assert intake["status"] == "draft" and intake["editable"] is True
    assert intake["source_text_masked"] and intake["field_meta"] and intake["field_evidence"]

    confirmed = client.post(
        f"/api/passes/intake/{intake['intake_id']}/confirm",
        json={"contract": {"product_name": "15회 이용권", "price": 300000}},
    )
    assert confirmed.status_code == 201, confirmed.text
    rec = client.get(f"/api/passes/{confirmed.json()['pass_id']}/ocr-record").json()
    assert rec["has_record"] is True and rec["editable"] is True
    assert rec["source_text_masked"] and rec["field_meta"]

    # OCR 기록이 없는 이용권도 수정 가능 상태를 돌려준다
    no_record = client.get("/api/passes/pass-a/ocr-record").json()
    assert no_record["has_record"] is False and no_record["editable"] is True
