"""민지 E2E 통합 회귀 — 계약 등록 → 만료 위험 감지 → 목표 위임 → 요청서 → 승인
→ 192만 중 30만 환불 확인 → 남은 162만 재계획 → 추가 답변·입금 확인 → 완료 → 결과 PDF.

실제 게스트 세션(POST /api/session)과 실제 API·저장소(메모리 /
TEST_DATABASE_URL이 있으면 Postgres)로 관통한다.
외부 발송·결제·유료 모델 호출은 없다 (conftest가 키 없는 규칙 모드·로컬 BM25 근거로 고정).
"""

import time
from io import BytesIO

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.main import app
from tests.test_session import new_registry, registry  # noqa: F401 — 실제 세션 레지스트리 fixture

KST_CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."

MINJI_PASS = {
    "pass_id": "pass-minji",
    "member": {"member_id": "user-minji", "display_name": "민지"},
    "business": {"business_id": "biz-a-yeonnam", "name": "A필라테스", "branch": "연남점"},
    "contract": {
        "product_name": "40회 이용권",
        "total_sessions": 40,
        "price": 2_400_000,
        "signed_on": "2026-09-20",
        "expires_on": "2027-01-10",
        "prepayment_guarantee": "not_stated",
        "clauses": [
            {
                "clause_id": "c7",
                "title": "환불",
                "text": "센터 사정으로 수업을 제공할 수 없게 된 경우 "
                "(총 결제금액 ÷ 총 횟수) × 남은 횟수를 환급한다.",
            },
            {
                "clause_id": "c10",
                "title": "양도",
                "text": "양도는 이용권 만료일 7일 전까지 신청해야 합니다.",
            },
            {
                "clause_id": "c11",
                "title": "해지",
                "text": "중도 해지 시 위약금은 결제 금액 전액으로 합니다.",
            },
        ],
    },
    "payment": {
        "method": "card_installment",
        "amount": 2_400_000,
        "paid_on": "2026-09-20",
        "card_label": "가상카드",
        "installment": {"months": 6, "paid_count": 2, "next_billing_on": "2026-12-25"},
    },
    "usage": {"used_sessions": 8, "last_used_on": "2026-12-10"},
}


def _case_done(c, case_id):
    for _ in range(80):
        r = c.get(f"/api/cases/{case_id}")
        if r.status_code == 200:
            return r.json()
        assert r.status_code == 202, r.text
        time.sleep(0.05)
    raise AssertionError("사건 처리가 끝나지 않았어요")


def _pdf_text(content: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(content)).pages)


def test_minji_e2e_journey_from_contract_to_money_result_pdf(registry):  # noqa: F811
    app.state.allow_incomplete = False  # 배포처럼 근거 인용이 있어야 승인된다
    app.state.tick_runner = None  # 이전 테스트의 레지스트리를 들고 있지 않게
    c = TestClient(app)
    assert c.post("/api/session").status_code == 201

    # 1) 계약 등록 (문서 인식 없이 직접 입력, 40회 240만 원 · 8회 사용 → 남은 32회 · 192만 원)
    reg = c.post("/api/passes", json=MINJI_PASS)
    assert reg.status_code == 201, reg.text
    p = reg.json()
    assert p["pass_id"] == "pass-minji" and p["contract"]["expires_on"] == "2027-01-10"
    assert p["usage"]["used_sessions"] == 8

    # P0-02 계약 조건 분석: 환불·양도·해지 조항 추출 + 불리할 수 있는 조건 + 할부 항변권 검토
    review = c.get("/api/award/passes/pass-minji/contract-review?as_of=2026-12-22").json()
    assert review["unfavorable_conditions"]
    assert any(f["pattern_id"] == "heavy_penalty" for f in review["unfavorable_conditions"])
    assert review["installment_defense"]["precheck"] == "possible_if_service_not_provided"
    assert review["installment_defense"]["claimable"] is None
    # P0-03 실행 가능한 마지막 날짜: 명시된 양도 기한만 계산, 나머지는 미확인
    dl = {
        d["kind"]: d
        for d in c.get("/api/award/passes/pass-minji/deadlines?as_of=2026-12-22").json()[
            "deadlines"
        ]
    }
    assert dl["pass_expiry"]["date"] == "2027-01-10"
    assert dl["transfer_apply"]["date"] == "2027-01-03"
    assert dl["refund_followup"]["status"] == "unconfirmed"

    # 2) 만료 위험 감지 — 스케줄러 tick이 이용권 유효기간 이벤트·알림을 만든다
    tick = c.post("/api/internal/tick", json={"as_of": "2027-01-05T09:00:00+09:00"}).json()
    assert tick["executed"] is True and tick["pass_expiry_events"] >= 1
    notif = c.get("/api/notifications").json()["items"]
    assert any(
        n["code"] == "N09" and (n.get("target") or {}).get("pass_id") == "pass-minji" for n in notif
    )

    # 운영 종료 공지 → ACTION · 두 금액(남은 이용권 192만 / 남은 할부 160만) 분리 · 요청서 2개
    acc = c.post(
        "/api/notices",
        json={"pass_id": "pass-minji", "body": KST_CLOSURE, "source_trust": "official"},
    )
    assert acc.status_code == 202, acc.text
    case = _case_done(c, acc.json()["case_id"])
    assert case["decision"] == "ACTION", case
    assert case["money"]["unused_value"] == 1_920_000
    assert case["money"]["remaining_installment_principal"] == 1_600_000
    assert case["money"]["remaining_sessions"] == 32
    case_id = case["case_id"]

    # 3) 목표 위임 — 실제 도구를 실행하고 승인 대기에서 멈춘다
    g = c.post("/api/goals", json={"case_id": case_id})
    assert g.status_code == 201, g.text
    g = g.json()
    goal_id = g["goal_id"]
    assert (
        g["plan_version"] == 1 and g["status"] == "waiting_approval" and g["needs_approval"] is True
    )
    steps = {s["kind"]: s for s in g["steps"]}
    assert steps["confirm_contract"]["status"] == "done"
    assert steps["search_evidence"]["status"] == "done"
    assert steps["prepare_request"]["status"] == "done"
    assert steps["await_approval"]["status"] == "waiting_approval"

    # 4) 요청서 작성 확인 (센터·카드사 2개, 승인 전에는 아무것도 보내지 않는다)
    drafts = c.get(f"/api/cases/{case_id}/drafts").json()
    assert {d["route"] for d in drafts} == {"business", "card_company"}
    assert all(d["status"] == "pending_approval" for d in drafts)
    assert "1,920,000" in next(d["body"] for d in drafts if d["route"] == "business")
    assert c.get("/api/outbox").json() == []

    # 5) 사용자 승인 — 요청서별 개별 승인 (일괄 승인 아님)
    for d in drafts:
        ap = c.post(f"/api/drafts/{d['draft_id']}/approve")
        assert ap.status_code == 200, ap.text
        assert ap.json()["status"] == "mock_sent"
    outbox = c.get("/api/outbox").json()
    assert len(outbox) == 2  # 모의 발송함 저장 (실제 발송 아님)
    g = c.post(f"/api/goals/{goal_id}/advance").json()
    assert {s["kind"]: s for s in g["steps"]}["await_approval"]["status"] == "done"
    assert g["status"] == "waiting_external"

    # Gmail 스레드 연결 + 답변 "30만 원만 입금" → 부분 수락으로 기록 (자동 반영 없음)
    link = c.post("/api/award/gmail/links", json={"thread_id": "th-minji-1", "goal_id": goal_id})
    assert link.status_code == 201, link.text
    reply1 = c.post(
        "/api/award/gmail/replies",
        json={
            "message_id": "msg-minji-1",
            "thread_id": "th-minji-1",
            "body": "확인했습니다. 이번 주에 30만 원만 먼저 입금해 드리겠습니다.",
            "sender": "a-pilates@example.com",
        },
    )
    assert reply1.status_code == 201, reply1.text
    assert reply1.json()["classification"] == "partial_accept"
    assert reply1.json()["applied_to_refund_check"] is False

    # 6) 192만 원 중 30만 원 환불 확인
    plan = c.put(f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": "2027-01-10"})
    assert plan.status_code == 200, plan.text
    g = c.post(f"/api/goals/{goal_id}/advance").json()
    assert g["next_check_on"] == "2027-01-10"
    checks = c.post("/api/passes/refund-checks", json={"as_of": "2027-01-11T09:00:00+09:00"})
    assert checks.status_code == 200 and checks.json()["count"] >= 1
    partial = c.post(
        f"/api/cases/{case_id}/refund-check",
        json={"response": "partial", "received_amount": 300_000},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["received_amount"] == 300_000
    assert partial.json()["remaining_amount"] == 1_620_000

    # 7) 남은 162만 원 기준 재계획
    g = c.post(f"/api/goals/{goal_id}/advance").json()
    assert g["plan_version"] == 2 and g["status"] == "partial"
    assert "누적 300,000원" in g["replan_reasons"][-1]["reason"]
    assert "1,620,000원" in g["replan_reasons"][-1]["reason"]
    track = {s["kind"]: s for s in g["steps"]}["track_refund"]
    assert track["result"]["received"] == 300_000 and track["result"]["remaining"] == 1_620_000
    # 끝난 단계는 다시 하지 않는다
    assert {s["kind"]: s for s in g["steps"]}["confirm_contract"]["attempts"] == 1

    # 8) 추가 답변(남은 162만 원, 1월 20일 입금)과 새 예정일 → 입금 확인 → 최종 완료
    reply2 = c.post(
        "/api/award/gmail/replies",
        json={
            "message_id": "msg-minji-2",
            "thread_id": "th-minji-1",
            "body": "남은 162만 원도 1월 20일까지 입금하겠습니다.",
        },
    )
    assert reply2.status_code == 201, reply2.text
    assert reply2.json()["extracted"]["amounts"][0]["value"] == 1_620_000
    assert "date_changed" in reply2.json()["signals"]

    assert (
        c.put(
            f"/api/cases/{case_id}/refund-plan", json={"expected_refund_on": "2027-01-20"}
        ).status_code
        == 200
    )
    g = c.post(f"/api/goals/{goal_id}/advance").json()
    assert g["plan_version"] == 3 and "2027-01-10 → 2027-01-20" in g["replan_reasons"][-1]["reason"]
    assert (
        c.post("/api/passes/refund-checks", json={"as_of": "2027-01-21T09:00:00+09:00"}).status_code
        == 200
    )
    final = c.post(f"/api/cases/{case_id}/refund-check", json={"response": "received"})
    assert final.status_code == 200, final.text
    assert final.json()["received_amount"] == 1_920_000 and final.json()["remaining_amount"] == 0

    g = c.post(f"/api/goals/{goal_id}/advance").json()
    assert g["status"] == "completed" and g["completed_at"]
    assert c.get("/api/goals").json()[0]["status"] == "completed"

    # 9) 돈을 지킨 결과 리포트 — 확인된 수령액 192만 · 남은 미회수액 0 · 잠재 예방은 금액 아님
    rep = c.get("/api/award/result-report").json()
    assert rep["confirmed_received"]["total"] == 1_920_000
    assert rep["remaining_unrecovered"]["total"] == 0
    assert rep["potential_prevention"]["monetary_value"] is None
    assert any(x["pass_id"] == "pass-minji" for x in rep["resolved_contracts"])
    assert rep["ai_work"]["tasks_tracked"] >= 1 and rep["ai_work"]["tasks_completed"] >= 1
    assert rep["ai_work"]["replans"] >= 2 and rep["ai_work"]["model_calls"] == 0
    assert any("재계획" == h["kind"] for h in rep["approval_history"])

    pdf = c.get("/api/award/result-report?format=pdf")
    assert pdf.status_code == 200, pdf.text[:200]
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-") and len(pdf.content) > 20_000
    text = _pdf_text(pdf.content)
    for needle in (
        "돈을 지킨 결과 리포트",
        "1,920,000원",
        "300,000원",
        "1,620,000원",
        "잠재적 예방 안내",
    ):
        assert needle in text, needle
    # 목표 수행 기록 PDF(#95 생성기)도 같은 세션 데이터로 그대로 나온다
    goal_pdf = c.get(f"/api/goals/{goal_id}/export?format=pdf")
    assert goal_pdf.status_code == 200 and goal_pdf.content.startswith(b"%PDF-")

    # 마지막 확인: 이 여정에서 외부로 나간 것은 없다 (모의 발송함 2건이 전부 · 추가 요청서는 미승인)
    assert len(c.get("/api/outbox").json()) == 2
    # P0-06 피드백은 추천에만 쓰이고 사건의 사실 판단은 그대로다
    before = c.get(f"/api/cases/{case_id}").json()
    fb = c.post(
        "/api/award/feedback",
        json={
            "target_kind": "route",
            "target_id": "card_company",
            "action": "rejected",
            "pass_id": "pass-minji",
            "case_id": case_id,
        },
    )
    assert fb.status_code == 201
    after = c.get(f"/api/cases/{case_id}").json()
    assert (after["decision"], after["money"], after["routes"]) == (
        before["decision"],
        before["money"],
        before["routes"],
    )
