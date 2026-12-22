"""J. 12단계 전체 사용자 여정 통합 테스트 (실제 세션 쿠키 + 메모리/Postgres 저장소).

① 계약서 촬영/등록 → ② 증빙 자동 연결 → ③ 소진 위험 발견 → ④ 계약 조건/행동 마감일 →
⑤ 개인별 대안 비교 → ⑥ 해결 요청 → ⑦ 근거 기반 요청서 준비 → ⑧ 사용자 승인 및 모의 발송 →
⑨ 상대방 답변·부분 환불 반영 → ⑩ 남은 금액 기준 재계획 → ⑪ 실제 확인 수령 증빙 기반 완료 →
⑫ 월간 리포트 및 PDF

반드시 확인: 192만 원 중 30만 원 수령 시 잔액 162만 원 유지 · 예정일 변경 · 중복 처리 ·
승인 만료 · 정정 공지 · 사용자 취소 · DB 재시작 영속성 · 세션 격리.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.approval import service
from app.main import app
from app.session import SessionCreateLimiter, SessionRegistry
from tests._v15_helpers import CONTRACT_TEXT, RECEIPT_TEXT, make_pdf

CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
OFFICIAL_REPLY = {
    "sender": "A필라테스 연남점 <notice@a-pilates.example>",
    "authentication_results": "mx.google.com; dkim=pass header.i=@a-pilates.example; spf=pass",
}
FULL = 1_920_000
PARTIAL = 300_000
LEFT = FULL - PARTIAL  # 1,620,000


@pytest.fixture
def journey(tmp_path):
    """빈 fixture 폴더의 새 SessionRegistry (예제 이용권 없이 계약서 업로드로 시작)."""
    st = app.state
    old = st.sessions, st.session_limiter, st.step_delay, st.allow_incomplete
    st.sessions = SessionRegistry(tmp_path, ttl_s=3600, max_sessions=10)
    st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    st.step_delay, st.allow_incomplete = 0, True
    service.set_approval_clock(None)
    try:
        yield st.sessions, tmp_path
    finally:
        st.sessions, st.session_limiter, st.step_delay, st.allow_incomplete = old
        service.set_approval_clock(None)


def guest() -> TestClient:
    c = TestClient(app)
    r = c.post("/api/session")
    assert r.status_code == 201 and r.json()["created"] is True, r.text
    return c


def _upload(client, text: str, name: str) -> dict:
    r = client.post(
        "/api/passes/intake/uploads",
        files={"file": (name, make_pdf([text]), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _tick(client, as_of: str) -> dict:
    r = client.post("/api/passes/refund-checks", json={"as_of": as_of})
    assert r.status_code == 200, r.text
    return r.json()


def _respond(client, case_id: str, body: dict) -> dict:
    r = client.post(f"/api/cases/{case_id}/refund-check", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_twelve_step_journey_end_to_end(journey):
    sessions, _tmp = journey
    c = guest()
    c2 = guest()  # 다른 사용자 (세션 격리 확인용)

    # ── ① 계약서 촬영/등록 (OCR 초안 → 확정) ────────────────────────────────
    intake = _upload(c, CONTRACT_TEXT, "contract.pdf")
    assert intake["ocr_status"] == "text_layer" and intake["clauses"]
    conf = c.post(f"/api/passes/intake/{intake['intake_id']}/confirm")
    assert conf.status_code == 201, conf.text
    p = conf.json()
    pid = p["pass_id"]
    assert p["business"]["name"] == "A필라테스" and p["business"]["branch"] == "연남점"
    assert p["contract"]["total_sessions"] == 40 and p["contract"]["price"] == 2_400_000
    assert (
        p["contract"]["signed_on"] == "2026-09-20" and p["contract"]["expires_on"] == "2026-12-31"
    )
    assert p["payment"]["method"] == "card_installment"
    assert p["payment"]["installment"]["months"] == 6
    assert p["payment"]["installment"]["paid_count"] == 2
    assert p["payment"]["installment"]["next_billing_on"] == "2026-12-20"
    assert p["usage"]["used_sessions"] == 8
    clauses = c.get(f"/api/passes/{pid}/clauses").json()["clauses"]
    assert any("환불" in x["title"] for x in clauses)
    assert any("양도" in x["title"] for x in clauses)

    # ── ② 증빙 자동 연결 (영수증 자동 연결 + 애매한 증빙 확인 대기) ─────────
    _upload(c, RECEIPT_TEXT, "receipt.pdf")
    ev = c.get("/api/passes/" + pid + "/evidence").json()
    # 계약서(①)와 영수증(②) 둘 다 자동 연결됐다
    assert ev["linked_count"] == 2 and ev["pending_confirmation_count"] == 0
    receipt = next(i for i in ev["items"] if i["kind"] == "receipt")
    contract_ev = next(i for i in ev["items"] if i["kind"] == "contract")
    assert contract_ev["status"] == "linked" and contract_ev["linked_by"] == "auto"
    assert receipt["pass_id"] == pid
    assert receipt["linked_by"] == "auto" and receipt["confidence"] >= 0.75
    assert {"business_name", "signed_on", "amount"} <= {b["field"] for b in receipt["basis"]}
    # 같은 영수증을 다시 등록해도 중복 0
    dup = c.post(
        "/api/evidence-items",
        json={
            "kind": "receipt",
            "identifiers": {
                "business_name": "A필라테스 연남점",
                "signed_on": "2026-09-20",
                "amount": 2_400_000,
                "total_sessions": 40,
            },
            "filename": "receipt.pdf",
        },
    ).json()
    assert dup["duplicate"] is True
    assert len(c.get("/api/evidence-items").json()["items"]) == 2
    # 애매한 증빙(업체명만) → 확인 대기 → 사용자 확인
    amb = c.post(
        "/api/evidence-items",
        json={
            "kind": "sms",
            "identifiers": {"business_name": "A필라테스"},
            "text": "A필라테스 안내",
        },
    ).json()
    assert amb["status"] == "needs_confirmation" and amb["pass_id"] == pid
    confirmed = c.post(f"/api/evidence-items/{amb['evidence_id']}/confirm").json()
    assert confirmed["status"] == "linked" and confirmed["linked_by"] == "user"

    # ── ③ 소진 위험 발견 (실측 이용 기록 → 만료 위험) ──────────────────────
    for used, on in [(6, "2026-11-01"), (8, "2026-11-22")]:
        r = c.post(f"/api/passes/{pid}/usage", json={"used_sessions": used, "on": on})
        assert r.status_code == 200, r.text
    pace = c.get(f"/api/passes/{pid}/usage-pace", params={"as_of": "2026-12-01"}).json()
    assert pace["status"] == "likely_unused" and pace["projected_unused_value"] > 0
    recalc = c.post(
        f"/api/passes/{pid}/prevention-plan/recompute", json={"as_of": "2026-12-01"}
    ).json()
    assert recalc["changed"] is True and recalc["risks"][0]["kind"] == "expiry_unused"
    assert recalc["notifications"]  # 만료 위험 알림 (한 번)

    # ── ④ 계약 조건/행동 마감일 (실제 날짜로만 계산 · 법령 · 할부 항변) ──────
    plan = c.get(f"/api/passes/{pid}/prevention-plan", params={"as_of": "2026-12-01"}).json()
    deadlines = plan["deadlines"]
    auto = next(
        d for d in deadlines if d.get("clause_id") in plan["clauses_by_category"]["auto_payment"]
    )
    assert auto["date"] == "2026-12-13"  # 다음 청구일 2026-12-20 - 7일
    exp = next(d for d in deadlines if d["kind"] == "expires_on")
    assert exp["date"] == "2026-12-31" and exp["days_left"] == 30
    assert any(f["kind"] == "transfer_fee" for x in plan["unfavorable_clauses"] for f in x["flags"])
    assert any(
        link["source_id"] == "yoga_pilates_terms" and link["in_force"]
        for link in plan["legal_basis"]["links"]
    )
    assert plan["installment_defense"]["eligible"] == "needs_info"  # 사유 없이 확정하지 않음
    with_grounds = c.get(
        f"/api/passes/{pid}/prevention-plan",
        params={"as_of": "2026-12-01", "grounds": [2]},
    ).json()
    assert with_grounds["installment_defense"]["eligible"] == "confirmed"
    assert with_grounds["installment_defense"]["possible_amount"] == 1_600_000

    # ── ⑤ 개인별 대안 비교 (확인된 목표 반영 · 일정 비교 · 추천) ─────────────
    r = c.put(
        f"/api/passes/{pid}/preference",
        json={"goal": "want_to_end", "confirmed_at": "2026-11-30T10:00:00+09:00"},
    )
    assert r.status_code == 200, r.text
    pf = c.post(
        "/api/portfolio",
        json={
            "as_of": "2026-12-01",
            "availability": [{"weekday": 0, "slots": 2, "confirmed": True}],
            "calendar_events": [
                {
                    "title": "개인 일정",
                    "start": "2026-12-07T10:00:00+09:00",
                    "end": "2026-12-07T11:00:00+09:00",
                }
            ],
        },
    ).json()
    item = next(i for i in pf["items"] if i["pass_id"] == pid)
    alts = {a["option"]: a for a in item["alternatives"]}
    assert alts["refund"]["available"] == "possible"
    assert alts["refund"]["estimated_amount"] == FULL
    assert alts["transfer"]["available"] == "needs_confirmation"
    assert item["feasibility"]["computed"] is True
    assert item["feasibility"]["possible_to_exhaust"] is False
    rec = next(x for x in pf["recommendations"] if x["pass_id"] == pid)
    assert rec["suggestion"] == "refund" and "이용 종료 희망" in rec["why"]
    assert pf["calendar"]["written_to_calendar"] is False

    # ── ⑥ 해결 요청 (운영 종료 공지 → 사건) ─────────────────────────────────
    nr = c.post(
        "/api/notices",
        json={"pass_id": pid, "body": CLOSURE, "source_trust": "official"},
    )
    assert nr.status_code == 202, nr.text
    acc = nr.json()
    cid = acc["case_id"]
    case = c.get(acc["case_url"]).json()
    assert case["decision"] == "ACTION"
    assert "business" in [str(r) for r in case["routes"]] or "business" in case["routes"]
    assert case["money"]["unused_value"] == FULL

    # ── ⑦ 근거 기반 요청서 준비 (근거·스냅샷·금액) ─────────────────────────
    drafts = c.get(f"/api/cases/{cid}/drafts").json()
    d = next(x for x in drafts if x["route"] == "business")
    assert d["status"] == "pending_approval"
    assert "1,920,000" in d["body"]
    assert d["snapshot"]["contract_version"] == 1 and d["snapshot"]["pass_hash"]
    assert d["citations"] or d["evidence"]

    # ── ⑧ 사용자 승인 및 모의 발송 (승인 만료 → 복구 → 승인 → 중복 0) ───────
    # 먼저 24시간이 지난 승인은 409 approval_expired 로 막고 자동 발송하지 않는다
    from datetime import UTC, datetime, timedelta

    created = datetime.fromisoformat(d["created_at"]).astimezone(UTC)
    service.set_approval_clock(lambda: created + timedelta(hours=24, seconds=5))
    expired = c.post(f"/api/drafts/{d['draft_id']}/approve")
    assert expired.status_code == 409 and expired.json()["error"] == "approval_expired"
    assert c.get("/api/outbox").json() == []
    # 복구(재검증) → 새 승인 버전 → 승인
    rev = c.post(f"/api/drafts/{d['draft_id']}/reverify")
    assert rev.status_code == 201, rev.text
    d2 = rev.json()
    assert d2["draft_id"] != d["draft_id"] and d2["status"] == "pending_approval"
    assert c.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 409
    service.set_approval_clock(lambda: created + timedelta(hours=25, minutes=30))
    ap = c.post(f"/api/drafts/{d2['draft_id']}/approve")
    assert ap.status_code == 200, ap.text
    # 승인 즉시 모의 발송함 1건 (실제 발송 아님)
    assert ap.json()["status"] in ("approved", "mock_sent")
    # 중복 승인 → 발송함은 여전히 1건
    assert c.post(f"/api/drafts/{d2['draft_id']}/approve").status_code == 200
    outbox = c.get("/api/outbox").json()
    assert len(outbox) == 1 and outbox[0]["draft_id"] == d2["draft_id"]
    assert c.post(f"/api/drafts/{d2['draft_id']}/sent").status_code == 200
    service.set_approval_clock(None)

    # 환불 예정일 기록 (같은 날짜를 다시 보내도 기록 1건)
    plan1 = c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
    assert plan1.status_code == 200, plan1.text
    assert plan1.json()["expected_refund_amount"] == FULL
    n_records = len(c.get("/api/records").json())
    plan_again = c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
    assert plan_again.status_code == 200
    assert len(c.get("/api/records").json()) == n_records  # 같은 예정일은 기록을 또 남기지 않음

    # ── ⑨ 상대방 답변·부분 환불 반영 (30만 원) ─────────────────────────────
    c.post("/api/replies/threads", json={"thread_id": "th-1", "case_id": cid})
    reply = c.post(
        "/api/replies",
        json={
            "message_id": "msg-1",
            "thread_id": "th-1",
            "text": "안녕하세요. 우선 30만 원만 환불해 드리고 나머지는 정리 후 안내드리겠습니다.",
            "subject": "Re: 운영 종료 환불 요청",
            **OFFICIAL_REPLY,
        },
    )
    assert reply.status_code == 201, reply.text
    rj = reply.json()
    assert rj["classification"] == "partial_accept" and rj["trusted"] is True
    assert rj["extracted"]["offered_amount"] == PARTIAL
    assert rj["comparison"]["relation"] == "partial_agreed"
    assert rj["comparison"]["remaining_after"] == LEFT
    # 확인 전에는 계획이 그대로
    assert c.get(f"/api/cases/{cid}/refund-plan").json()["received_amount"] is None
    conf_reply = c.post("/api/replies/msg-1/confirm", json={"confirm": True}).json()
    assert conf_reply["applied"] is True
    assert conf_reply["applied_detail"]["settlement"]["promised_amount"] == PARTIAL
    assert conf_reply["applied_detail"]["settlement"]["final_settlement"] is False
    assert conf_reply["applied_detail"]["settlement"]["target_amount"] == FULL

    # 예정일(12/25)이 지나 H9 확인 요청 → 일부만 받았어요 30만 원
    assert _tick(c, "2026-12-25T23:00:00+09:00")["count"] == 0
    ticked = _tick(c, "2026-12-26T09:00:00+09:00")
    assert ticked["count"] == 1
    got = _respond(
        c,
        cid,
        {
            "response": "partial",
            "received_amount": PARTIAL,
            "at": "2026-12-26T11:00:00+09:00",
            "client_request_id": "req-partial-0001",
        },
    )
    assert (got["expected_refund_amount"], got["received_amount"], got["remaining_amount"]) == (
        FULL,
        PARTIAL,
        LEFT,
    )
    assert got["status"] == "partial" and got["settles_all"] is False
    # 중복 처리: 같은 요청 id 재전송·같은 금액 다시 눌러도 잔액 162만 원 유지
    again = _respond(
        c,
        cid,
        {
            "response": "partial",
            "received_amount": PARTIAL,
            "at": "2026-12-26T11:05:00+09:00",
            "client_request_id": "req-partial-0001",
        },
    )
    assert again["received_amount"] == PARTIAL and again["remaining_amount"] == LEFT
    plan_now = c.get(f"/api/cases/{cid}/refund-plan").json()
    assert plan_now["expected_refund_amount"] == FULL
    assert plan_now["received_amount"] == PARTIAL and plan_now["remaining_amount"] == LEFT
    basis = c.get(f"/api/cases/{cid}/settlement").json()
    assert (basis["target_amount"], basis["received_amount"], basis["remaining_amount"]) == (
        FULL,
        PARTIAL,
        LEFT,
    )

    # ── ⑩ 남은 금액(162만 원) 기준 재계획 · 예정일 변경 ────────────────────
    moved = c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2027-01-10"})
    assert moved.status_code == 200, moved.text
    mv = moved.json()
    assert mv["status"] == "waiting" and mv["expected_refund_on"] == "2027-01-10"
    assert (mv["expected_refund_amount"], mv["received_amount"], mv["remaining_amount"]) == (
        FULL,
        PARTIAL,
        LEFT,
    )
    assert [h["response"] for h in mv["history"]] == ["partial"]
    # 후속 요청서는 승인 대기 초안으로만 준비 (발송함 늘지 않음)
    fu = c.post(f"/api/cases/{cid}/followup-request")
    assert fu.status_code == 201, fu.text
    assert fu.json()["status"] == "pending_approval" and fu.json()["outbox_written"] is False
    assert len(c.get("/api/outbox").json()) == 1
    # 월간 리포트(완료 전) — 실제 30만 원 / 예상 162만 원 분리
    dec_live = c.post(
        "/api/reports/monthly/generate", json={"month": "2026-12", "as_of": "2026-12-31"}
    ).json()
    assert dec_live["actual"]["total"] == PARTIAL
    assert dec_live["expected"]["total"] == LEFT
    # 새 예정일 지남 → 다시 확인 요청 (중복 0)
    assert _tick(c, "2027-01-11T09:00:00+09:00")["count"] == 1
    assert _tick(c, "2027-01-11T12:00:00+09:00")["count"] == 0

    # ── ⑪ 실제 확인 수령 증빙 기반 완료 ────────────────────────────────────
    # 남은 금액과 다른 금액으로 '다 받았어요'는 거부 (1원이라도)
    wrong = c.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "received", "received_amount": LEFT - 1},
    )
    assert wrong.status_code == 422 and wrong.json()["error"] == "invalid_amount"
    done = c.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "received", "at": "2027-01-11T10:00:00+09:00"},
    )
    assert done.status_code == 200, done.text
    dj = done.json()
    assert (dj["status"], dj["settles_all"]) == ("resolved", True)
    assert (dj["received_amount"], dj["remaining_amount"]) == (FULL, 0)
    # 중복·반대 응답 방어
    same = c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"})
    assert same.status_code == 200 and same.json()["responded_at"] == dj["responded_at"]
    bad = c.post(f"/api/cases/{cid}/refund-check", json={"response": "not_received"})
    assert bad.status_code == 409 and bad.json()["error"] == "already_resolved"
    # 이용권이 해결 상태 (이후 공지는 SILENT)
    p_done = c.get(f"/api/passes/{pid}").json()
    assert any(r["kind"] == "refund_received" and r["settles_all"] for r in p_done["resolutions"])
    silent = c.post(
        "/api/notices",
        json={
            "pass_id": pid,
            "body": "A필라테스 연남점 1월 5일부로 운영을 종료합니다.",
            "source_trust": "official",
        },
    )
    assert silent.status_code == 202
    assert c.get(silent.json()["case_url"]).json()["decision"] == "SILENT"

    # ── ⑫ 월간 리포트 및 PDF ───────────────────────────────────────────────
    dec = c.post(
        "/api/reports/monthly/generate", json={"month": "2026-12", "as_of": "2026-12-31"}
    ).json()
    assert dec["actual"]["total"] == PARTIAL  # 12월 실제 수령은 30만 원뿐
    assert dec["expected"]["total"] == 0  # 다 받았으니 남은 예상 없음
    jan = c.get("/api/reports/monthly/2027-01").json()
    assert jan["actual"]["total"] == LEFT and jan["actual"]["items"][0]["kind"] == "refund_final"
    assert jan["expected"]["total"] == 0
    for month in ("2026-12", "2027-01"):
        pdf = c.get(f"/api/reports/monthly/{month}/pdf")
        assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
        assert f"ttedon-monthly-{month}.pdf" in pdf.headers["content-disposition"]

    # ── 세션 격리: 다른 세션에서는 아무것도 보이지 않는다 ───────────────────
    assert c2.get("/api/passes").json() == []
    assert c2.get("/api/evidence-items").json()["count"] == 0
    assert c2.get(f"/api/passes/{pid}").status_code == 404
    assert c2.get(f"/api/cases/{cid}").status_code == 404
    assert c2.get(f"/api/cases/{cid}/drafts").status_code == 404
    assert c2.get(f"/api/drafts/{d2['draft_id']}").status_code == 404
    assert c2.post(f"/api/drafts/{d2['draft_id']}/approve").status_code == 404
    assert c2.get(f"/api/cases/{cid}/refund-plan").status_code == 404
    empty = c2.get("/api/reports/monthly/2026-12").json()
    assert empty["actual"]["total"] == 0 and empty["expected"]["total"] == 0
    assert c2.get("/api/outbox").json() == []
    assert c2.get("/api/passes/" + pid + "/evidence").status_code == 404

    # 세션 종료(사용자 취소) → 같은 쿠키로 더 못 쓴다
    assert c.delete("/api/session").status_code == 204
    assert c.get("/api/passes").status_code == 401


def test_correction_notice_invalidates_old_request_and_closes_refund_check(journey):
    """정정 공지: 원래 사건의 대기 요청서는 무효, 환불 확인은 접힘, 정정 사건은 HOLD."""
    c = guest()
    intake = _upload(c, CONTRACT_TEXT, "contract.pdf")
    pid = c.post(f"/api/passes/intake/{intake['intake_id']}/confirm").json()["pass_id"]
    nr = c.post("/api/notices", json={"pass_id": pid, "body": CLOSURE, "source_trust": "official"})
    first_case = c.get(nr.json()["case_url"]).json()
    first_notice = nr.json()["notice_id"]
    d = next(
        x
        for x in c.get(f"/api/cases/{first_case['case_id']}/drafts").json()
        if x["route"] == "business"
    )
    c.put(
        f"/api/cases/{first_case['case_id']}/refund-plan", json={"expected_refund_on": "2026-12-25"}
    )

    fix = c.post(
        "/api/notices",
        json={
            "pass_id": pid,
            "body": "연남점은 폐업하지 않습니다. 정상 운영합니다.",
            "source_trust": "official",
            "corrects_notice_id": first_notice,
        },
    )
    assert fix.status_code == 202, fix.text
    fix_case = c.get(fix.json()["case_url"]).json()
    assert fix_case["decision"] == "HOLD"
    # 옛 대기 요청서는 무효
    assert c.get(f"/api/drafts/{d['draft_id']}").json()["status"] == "invalidated"
    # 정정 사건이 옛 사건을 대체한다고 기록하고, 다음 점검에서 옛 환불 확인은 접힌다
    assert fix_case["supersedes_case_id"] == first_case["case_id"]
    assert (
        _tick(c, "2026-12-27T09:00:00+09:00")["count"] == 0
    )  # 옛 사건·정정(HOLD) 모두 확인 요청 없음
    plan = c.get(f"/api/cases/{first_case['case_id']}/refund-plan").json()
    assert plan["status"] == "superseded"
    # 정정 사건에서 옛 사건 응답은 409
    r = c.post(f"/api/cases/{first_case['case_id']}/refund-check", json={"response": "received"})
    assert r.status_code == 409 and r.json()["error"] == "superseded"


def test_goal_cancel_and_user_cancel_stop_followup(journey):
    """사용자 취소: 맡긴 일 취소 후에는 진행하지 않고, 요청서 거절은 쿨다운을 남긴다."""
    c = guest()
    intake = _upload(c, CONTRACT_TEXT, "contract.pdf")
    pid = c.post(f"/api/passes/intake/{intake['intake_id']}/confirm").json()["pass_id"]
    case = c.get(
        c.post(
            "/api/notices", json={"pass_id": pid, "body": CLOSURE, "source_trust": "official"}
        ).json()["case_url"]
    ).json()
    goal = c.post("/api/goals", json={"case_id": case["case_id"]})
    assert goal.status_code in (200, 201), goal.text
    gid = goal.json()["goal_id"]
    cancelled = c.post(f"/api/goals/{gid}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    # 취소 뒤에는 진행(advance)을 눌러도 취소 상태 그대로 (새 단계·승인 없음)
    adv = c.post(f"/api/goals/{gid}/advance")
    assert adv.status_code == 200 and adv.json()["status"] == "cancelled"
    assert adv.json()["approval"]["approved_draft_ids"] == []
    # 요청서 거절 → 같은 조건의 추천 7일 쿨다운
    d = next(
        x for x in c.get(f"/api/cases/{case['case_id']}/drafts").json() if x["route"] == "business"
    )
    rej = c.post(f"/api/drafts/{d['draft_id']}/reject")
    assert rej.status_code == 200 and rej.json()["status"] == "rejected"
    declines = c.get(f"/api/passes/{pid}/declines").json()
    assert declines and declines[0]["declined_until"] > declines[0]["declined_at"]


# ---------------------------------------------------------------- DB 재시작 영속성 (Postgres)


def test_db_restart_persistence_postgres():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL 없음: Postgres 재시작 영속성 테스트 건너뜀")
    from app.approval.pg_store import beat, init_db, open_pool
    from app.session import PgSessionRegistry

    pool = open_pool(url, max_size=10)
    init_db(pool)
    with pool.connection() as conn:
        conn.execute("TRUNCATE sessions CASCADE")
        conn.execute("TRUNCATE workers")
    beat(pool)
    st = app.state
    old = st.sessions, st.session_limiter, st.step_delay, st.allow_incomplete
    import tempfile

    empty = tempfile.mkdtemp(prefix="v15_empty_fixtures_")
    try:
        from pathlib import Path

        st.sessions = PgSessionRegistry(pool, Path(empty), ttl_s=3600, max_sessions=10)
        st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
        st.step_delay, st.allow_incomplete = 0, True
        c = guest()
        intake = _upload(c, CONTRACT_TEXT, "contract.pdf")
        pid = c.post(f"/api/passes/intake/{intake['intake_id']}/confirm").json()["pass_id"]
        _upload(c, RECEIPT_TEXT, "receipt.pdf")
        for used, on in [(6, "2026-11-01"), (8, "2026-11-22")]:
            c.post(f"/api/passes/{pid}/usage", json={"used_sessions": used, "on": on})
        nr = c.post(
            "/api/notices", json={"pass_id": pid, "body": CLOSURE, "source_trust": "official"}
        )
        cid = nr.json()["case_id"]
        c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
        _tick(c, "2026-12-26T09:00:00+09:00")
        _respond(
            c,
            cid,
            {"response": "partial", "received_amount": PARTIAL, "at": "2026-12-26T11:00:00+09:00"},
        )
        cookie = c.cookies.get("kch_session")

        # 서버 재시작: 같은 풀 위에 새 레지스트리 (메모리 캐시 없음)
        st.sessions = PgSessionRegistry(pool, Path(empty), ttl_s=3600, max_sessions=10)
        c_after = TestClient(app)
        c_after.cookies.set("kch_session", cookie)
        p_after = c_after.get(f"/api/passes/{pid}").json()
        assert p_after["contract"]["price"] == 2_400_000
        plan = c_after.get(f"/api/cases/{cid}/refund-plan").json()
        assert (
            plan["expected_refund_amount"],
            plan["received_amount"],
            plan["remaining_amount"],
        ) == (
            FULL,
            PARTIAL,
            LEFT,
        )
        assert c_after.get(f"/api/passes/{pid}/evidence").json()["linked_count"] == 2
        assert c_after.get("/api/reports/monthly/2026-12").json()["actual"]["total"] == PARTIAL
    finally:
        st.sessions, st.session_limiter, st.step_delay, st.allow_incomplete = old
        pool.close()
