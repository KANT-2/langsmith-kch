"""P0-03 실행 가능한 마지막 날짜 — 명시된 기한만 계산, 미명시는 미확인, 변경 영향 연동."""

from scripts.p0_repro._common import CLOSURE, client, notice

CLAUSES = [
    {
        "clause_id": "t1",
        "title": "양도",
        "text": "양도는 이용권 만료일 7일 전까지 신청해야 합니다.",
    },
    {
        "clause_id": "p1",
        "title": "휴회",
        "text": "휴회는 만료 14일 전까지 신청할 수 있습니다.",
    },
    {
        "clause_id": "r1",
        "title": "환불",
        "text": "환불 요청은 1월 5일까지 접수합니다.",
    },
    {
        "clause_id": "a1",
        "title": "자동결제",
        "text": "자동결제는 결제일 3일 전까지 해지할 수 있습니다.",
    },
]
OVERRIDE = {"contract": {"clauses": CLAUSES, "expires_on": "2027-01-10"}}


def _deadlines(c, as_of="2026-12-22", pass_id="pass-a"):
    r = c.get(f"/api/award/passes/{pass_id}/deadlines?as_of={as_of}")
    assert r.status_code == 200, r.text
    return r.json()


def _by_kind(rows):
    return {r["kind"]: r for r in rows}


def test_explicit_deadlines_are_derived_and_unstated_are_unconfirmed():
    with client(OVERRIDE) as (c, _store):
        d = _deadlines(c)
        rows = _by_kind(d["deadlines"])
        assert rows["pass_expiry"]["date"] == "2027-01-10"
        assert (
            rows["pass_expiry"]["status"] == "upcoming" and rows["pass_expiry"]["days_left"] == 19
        )

        # 만료일 기준 N일 전 — 조항 원문에서 계산
        assert rows["transfer_apply"]["date"] == "2027-01-03"
        assert rows["transfer_apply"]["is_explicit"] is True
        assert rows["transfer_apply"]["basis"]["clause_id"] == "t1"
        assert "7일 전" in rows["transfer_apply"]["basis"]["derivation"]
        assert rows["pause_apply"]["date"] == "2026-12-27"
        assert rows["pause_apply"]["status"] == "due_soon" and rows["pause_apply"]["days_left"] == 5

        # 조항에 적힌 날짜 그대로
        assert rows["refund_request"]["date"] == "2027-01-05"

        # 기준이 결제일인 기한은 만료일로 추측하지 않는다
        assert rows["auto_debit_cancel"]["date"] is None
        assert rows["auto_debit_cancel"]["status"] == "unconfirmed"
        assert "기준이 되는 날짜" in rows["auto_debit_cancel"]["reason"]
        assert rows["auto_debit_cancel"]["is_explicit"] is False

        # 명시되지 않은 기한은 전부 미확인
        for kind in ("extension_apply", "refund_followup", "cancellation"):
            assert rows[kind]["date"] is None and rows[kind]["status"] == "unconfirmed"
            assert rows[kind]["reason"]
        assert d["confirmed_count"] == 4
        assert d["unconfirmed_count"] == len(d["deadlines"]) - 4


def test_statuses_passed_today_and_missing_expiry():
    with client(OVERRIDE) as (c, _store):
        rows = _by_kind(_deadlines(c, as_of="2027-01-03")["deadlines"])
        assert (
            rows["transfer_apply"]["status"] == "today" and rows["transfer_apply"]["days_left"] == 0
        )
        assert rows["pause_apply"]["status"] == "passed"
        assert rows["pass_expiry"]["status"] == "due_soon" and rows["pass_expiry"]["days_left"] == 7

    with client() as (c, _store):  # pass-a는 만료일이 없다
        rows = _by_kind(_deadlines(c)["deadlines"])
        assert rows["pass_expiry"]["date"] is None
        assert rows["pass_expiry"]["status"] == "unconfirmed"
        assert "유효기간" in rows["pass_expiry"]["reason"]


def test_refund_followup_uses_refund_plan_and_resolution():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        c.put(
            f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"}
        )
        rows = _by_kind(_deadlines(c)["deadlines"])
        assert rows["refund_followup"]["date"] == "2027-01-10"
        assert rows["refund_followup"]["basis"]["type"] == "refund_check"
        assert rows["refund_followup"]["case_id"] == case["case_id"]

        assert (
            c.post(
                "/api/passes/refund-checks", json={"as_of": "2027-01-11T09:00:00+09:00"}
            ).status_code
            == 200
        )
        ans = c.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
        assert ans.status_code == 200, ans.text
        rows = _by_kind(_deadlines(c)["deadlines"])
        assert rows["refund_followup"]["status"] == "done"


def test_deadline_impact_lists_goals_notifications_drafts_and_never_saves():
    with client(OVERRIDE) as (c, store):
        case = notice(c, CLOSURE)
        g = c.post("/api/goals", json={"case_id": case["case_id"]}).json()
        assert g["steps"]

        r = c.get(
            "/api/award/passes/pass-a/deadline-impact?new_expires_on=2027-02-10&as_of=2026-12-22"
        )
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["change"] == {
            "field": "contract.expires_on",
            "before": "2027-01-10",
            "after": "2027-02-10",
            "saved": False,
        }
        changes = _by_kind(out["deadlines"])
        assert changes["pass_expiry"]["changed"] is True
        assert changes["pass_expiry"]["after_date"] == "2027-02-10"
        assert changes["transfer_apply"]["after_date"] == "2027-02-03"
        assert changes["refund_request"]["changed"] is False
        assert out["goals"] and out["goals"][0]["goal_id"] == g["goal_id"]
        assert all(d["needs_reapproval"] for d in out["drafts"])
        notif = out["notifications"]
        assert [s["on"] for s in notif["payment_reminder_schedule_before"]] == [
            "2027-01-03",
            "2027-01-07",
            "2027-01-10",
        ]
        assert [s["on"] for s in notif["payment_reminder_schedule_after"]] == [
            "2027-02-03",
            "2027-02-07",
            "2027-02-10",
        ]
        # 미리보기는 저장하지 않는다
        assert store.get_pass("pass-a").contract.expires_on.isoformat() == "2027-01-10"
        assert c.get("/api/award/passes/nope/deadlines").status_code == 404
        assert c.get("/api/award/passes/nope/deadline-impact").status_code == 404


def test_deadline_impact_works_when_pass_has_no_expiry_and_goal_has_next_check():
    """만료일이 없는 이용권에 확인일이 잡힌 맡긴 일이 있어도 500이 나지 않는다."""
    with client() as (c, _store):
        assert c.get("/api/passes/pass-a").json()["contract"]["expires_on"] is None
        case = notice(c, CLOSURE)
        g = c.post("/api/goals", json={"case_id": case["case_id"]}).json()
        for d in c.get(f"/api/cases/{case['case_id']}/drafts").json():
            assert c.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200
        c.put(
            f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"}
        )
        assert c.post(f"/api/goals/{g['goal_id']}/advance").json()["next_check_on"]
        r = c.get("/api/award/passes/pass-a/deadline-impact?new_expires_on=2027-03-31")
        assert r.status_code == 200, r.text
        assert r.json()["change"]["before"] is None
        assert r.json()["goals"][0]["affected"] is False
