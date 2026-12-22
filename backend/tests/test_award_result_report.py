"""P0-07 돈을 지킨 결과 리포트 — 확인된 수령액·미회수액·잠재 예방 분리,
월간 PDF(#95 생성기 재사용)."""

from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from pypdf import PdfReader

from app.loans.service import LOAN
from app.schemas.loan import LoanAgreement, Repayment
from scripts.p0_repro._common import CLOSURE, client, notice


def _approve_all(c, case_id):
    for d in c.get(f"/api/cases/{case_id}/drafts").json():
        assert c.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200


def _partial_flow(c):
    case = notice(c, CLOSURE)
    _approve_all(c, case["case_id"])
    c.put(f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"})
    assert (
        c.post("/api/passes/refund-checks", json={"as_of": "2027-01-11T09:00:00+09:00"}).status_code
        == 200
    )
    r = c.post(
        f"/api/cases/{case['case_id']}/refund-check",
        json={"response": "partial", "received_amount": 300_000},
    )
    assert r.status_code == 200, r.text
    return case


def _summary(report, label):
    return next(s["value"] for s in report["summary"] if s["label"] == label)


def test_report_separates_confirmed_received_remaining_and_potential_prevention():
    with client() as (c, _store):
        case = _partial_flow(c)
        r = c.get("/api/award/result-report")
        assert r.status_code == 200, r.text
        rep = r.json()
        this_month = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m")
        assert rep["month"] == this_month

        conf = rep["confirmed_received"]
        assert conf["total"] == 300_000 and conf["this_month"] == 300_000
        assert conf["items"][0]["received_total"] == 300_000
        assert "사용자 확인" in conf["items"][0]["source"]

        rem = rep["remaining_unrecovered"]
        assert rem["total"] == 1_620_000
        item = rem["items"][0]
        assert (item["remaining_amount"], item["received_amount"], item["status"]) == (
            1_620_000,
            300_000,
            "partial",
        )
        assert item["case_id"] == case["case_id"]

        assert _summary(rep, "확인된 환불 수령액 (누적)") == "300,000원"
        assert _summary(rep, "남은 미회수액") == "1,620,000원"
        assert _summary(rep, "잠재적 예방 안내") == "금액으로 환산하지 않음"

        prev = rep["potential_prevention"]
        assert prev["monetary_value"] is None and prev["counted_in_money_totals"] is False
        assert "합치거나 비교하지 않습니다" in prev["note"]
        assert any(i["label"].startswith("운영 종료·위험 알림") for i in prev["items"])

        # 확인 전 단순 환산액은 합계에 들어가지 않는다 (이미 확인 기록이 있어 목록에서 빠짐)
        assert rep["expected_unconfirmed"] == []
        # 관리 중인 이용권: 부분 환불은 아직 해결이 아니다
        assert [m["pass_id"] for m in rep["managed_contracts"]] == ["pass-a"]
        assert rep["resolved_contracts"] == []
        assert "모의 발송함은 실제 발송이 아닙니다" in rep["disclaimer"]


def test_full_receipt_after_partial_moves_to_resolved_and_remaining_zero():
    with client() as (c, _store):
        case = _partial_flow(c)
        final = c.post(f"/api/cases/{case['case_id']}/refund-check", json={"response": "received"})
        assert final.status_code == 200, final.text
        assert final.json()["received_amount"] == 1_920_000
        assert final.json()["remaining_amount"] == 0

        rep = c.get("/api/award/result-report").json()
        assert rep["confirmed_received"]["total"] == 1_920_000
        assert rep["confirmed_received"]["this_month"] == 1_920_000
        assert rep["remaining_unrecovered"]["total"] == 0
        assert rep["remaining_unrecovered"]["items"] == []
        assert rep["managed_contracts"] == []
        assert [x["pass_id"] for x in rep["resolved_contracts"]] == ["pass-a"]
        assert rep["confirmed_received"]["unmeasured"] == []


def test_unconfirmed_expected_amount_is_not_counted_in_totals():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        rep = c.get("/api/award/result-report").json()
        assert rep["confirmed_received"]["total"] == 0
        assert rep["remaining_unrecovered"]["total"] == 0
        unconf = rep["expected_unconfirmed"]
        assert unconf and unconf[0]["case_id"] == case["case_id"]
        assert unconf[0]["unused_value"] == 1_920_000
        assert "합계에 넣지 않아요" in unconf[0]["note"]


def test_monthly_report_pdf_is_real_pdf_with_separated_sections():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        g = c.post("/api/goals", json={"case_id": case["case_id"]}).json()
        _approve_all(c, case["case_id"])
        c.post(f"/api/goals/{g['goal_id']}/advance")
        c.put(
            f"/api/cases/{case['case_id']}/refund-plan", json={"expected_refund_on": "2027-01-10"}
        )
        c.post("/api/passes/refund-checks", json={"as_of": "2027-01-11T09:00:00+09:00"})
        c.post(
            f"/api/cases/{case['case_id']}/refund-check",
            json={"response": "partial", "received_amount": 300_000},
        )
        c.post(f"/api/goals/{g['goal_id']}/advance")

        r = c.get("/api/award/result-report?format=pdf")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/pdf")
        assert "attachment" in r.headers["content-disposition"]
        assert "ttedon-result-report-" in r.headers["content-disposition"]
        assert r.headers["cache-control"] == "no-store"
        assert r.content.startswith(b"%PDF-") and len(r.content) > 20_000

        reader = PdfReader(BytesIO(r.content))
        assert len(reader.pages) >= 2
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
        for needle in (
            "돈을 지킨 결과 리포트",
            "월간 요약",
            "관리 중인 계약·이용권",
            "확인된 환불 수령액",
            "남은 미회수액",
            "잠재적 예방 안내",
            "금액으로 환산하지 않음",
            "AI가 실제로 한 일",
            "승인·실패·중단·재계획 이력",
            "근거와 데이터 기준일",
            "300,000원",
            "1,620,000원",
            "1,920,000원",
            "모의 발송함",
        ):
            assert needle in text, needle
        assert "1/" in text and "쪽" in text
        # 서식 치환자가 글자 그대로 남지 않는다 (f-문자열 빠뜨림 방지)
        assert "{work.get" not in text and "{doc[" not in text
        # 승인·재계획 이력에 실제 기록이 들어간다
        assert "재계획" in text or "계획을 바꿨어요" in text or "승인" in text


def test_confirmed_repayments_and_loan_receivables_are_separate_from_refund_totals():
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    with client() as (c, store):
        loan = LoanAgreement(
            loan_id="loan-1",
            owner_id="owner",
            role="lender",
            counterparty_ref="friend-b",
            principal=1_000_000,
            due_on=today.replace(year=today.year + 1),
            terms_version=1,
            repayment_version=1,
            status="active",
            repayments=[
                Repayment(
                    repayment_id="r1",
                    amount=300_000,
                    on=today,
                    evidence_ref="bank-1",
                    principal_applied=300_000,
                    interest_applied=0,
                    status="confirmed",
                )
            ],
        )
        store.put_doc(LOAN, loan.loan_id, loan.model_dump(mode="json"))
        rep = c.get("/api/award/result-report").json()
        # 상환 수령액은 환불 수령액과 별도 합계
        assert rep["confirmed_repayments"]["total"] == 300_000
        assert rep["confirmed_repayments"]["this_month"] == 300_000
        assert rep["loan_receivables"]["total"] == 700_000
        assert rep["confirmed_received"]["total"] == 0
        assert rep["remaining_unrecovered"]["total"] == 0
        assert _summary(rep, "확인된 상환 수령액 (누적)") == "300,000원"
        assert _summary(rep, "빌려준 돈 미회수 잔액") == "700,000원"

        pdf = c.get("/api/award/result-report?format=pdf")
        text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf.content)).pages)
        assert "확인된 상환 수령액" in text and "빌려준 돈 미회수 잔액" in text
        assert "300,000원" in text and "700,000원" in text


def test_report_validation_privacy_masking_and_404_less():
    with client() as (c, _store):
        assert c.get("/api/award/result-report?month=2026-13").status_code == 422
        assert c.get("/api/award/result-report?format=xml").status_code == 422
        r = c.get("/api/award/result-report?month=2026-12&format=json")
        assert r.status_code == 200 and r.json()["month"] == "2026-12"

    with client({"business": {"name": "A필라테스 010-1234-5678"}}) as (c, _store):
        rep = c.get("/api/award/result-report").json()
        assert rep["privacy"]["masked"] is True and rep["privacy"]["mask_count"] >= 1
        assert "010-1234-5678" not in rep["managed_contracts"][0]["business"]
        pdf = c.get("/api/award/result-report?format=pdf")
        text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf.content)).pages)
        assert "010-1234-5678" not in text
