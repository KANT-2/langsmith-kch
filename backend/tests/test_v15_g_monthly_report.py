"""G. 월간 돈 약속 리포트 — 예상/실제/잠재 예방 분리·중복 방지·격리·PDF."""

from __future__ import annotations

from datetime import date

import pytest

from app.approval.store import InMemoryStore
from app.v15 import monthly_report as mr
from tests._v15_helpers import client_for
from tests.test_flow import notice, user


@pytest.fixture
def ctx():
    pass_a = user("pass-a", contract__expires_on="2026-12-31", usage__used_sessions=8)
    with client_for([pass_a]) as (c, store):
        yield c, store


def _setup_asked(client) -> str:
    case = notice(client)["case"]
    cid = case["case_id"]
    r = client.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
    assert r.status_code == 200, r.text
    tick = client.post("/api/passes/refund-checks", json={"as_of": "2026-12-26T09:00:00+09:00"})
    assert tick.status_code == 200 and tick.json()["count"] == 1
    return cid


def test_monthly_report_separates_actual_expected_and_prevented(ctx):
    client, store = ctx
    cid = _setup_asked(client)
    # 일부 입금 30만 원 (12/26) → 남은 162만 원
    r = client.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "partial", "received_amount": 300_000, "at": "2026-12-26T11:00:00+09:00"},
    )
    assert r.status_code == 200, r.text

    # 잠재 예방: 만료 위험 + 예방 알림 + 기록이 있는 이용권 (별도 pass)
    p2 = user(
        "pass-p",
        contract__expires_on="2026-12-31",
        contract__price=800_000,
        contract__total_sessions=20,
        payment__amount=800_000,
        usage__used_sessions=4,
    )
    store.save_pass(p2)
    for used, on in [(2, "2026-11-01"), (4, "2026-11-22")]:
        client.post("/api/passes/pass-p/usage", json={"used_sessions": used, "on": on})
    rec = client.post(
        "/api/passes/pass-p/prevention-plan/recompute", json={"as_of": "2026-12-01"}
    ).json()
    assert rec["risks"][0]["kind"] == "expiry_unused" and rec["notifications"]
    client.post(
        "/api/passes/pass-p/resolutions",
        json={"route": "business", "kind": "claim_filed", "note": "환불 요청 진행"},
    )

    r = client.post(
        "/api/reports/monthly/generate", json={"month": "2026-12", "as_of": "2026-12-31"}
    )
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["month"] == "2026-12"
    assert rep["period"] == {"start": "2026-12-01", "end": "2026-12-31"}
    assert rep["as_of"] == "2026-12-31"

    # 실제 수령액: 확인된 입금 30만 원만
    assert rep["actual"]["total"] == 300_000 and rep["actual"]["count"] == 1
    assert rep["actual"]["confirmed"] is True
    a = rep["actual"]["items"][0]
    assert a["kind"] == "refund_partial" and a["case_id"] == cid and a["amount"] == 300_000
    assert a["evidence_ref"].startswith(f"refund_check:{cid}@")

    # 예상 회수액: 아직 못 받은 162만 원 (실제 성과 아님)
    assert rep["expected"]["total"] == 1_620_000 and rep["expected"]["confirmed"] is False
    e = rep["expected"]["items"][0]
    assert e["case_id"] == cid and e["target_amount"] == 1_920_000
    assert e["received_so_far"] == 300_000 and e["amount"] == 1_620_000
    assert e["expected_refund_on"] == "2026-12-25"

    # 잠재적 예방 금액: 확정 아님 · 다른 합계에 더하지 않는다
    assert rep["prevented"]["confirmed"] is False
    assert rep["prevented"]["total"] > 0 and rep["prevented"]["count"] == 1
    pv = rep["prevented"]["items"][0]
    assert pv["pass_id"] == "pass-p" and pv["confirmed"] is False
    assert "확정" in pv["note"] and pv["basis"]
    t = rep["totals"]
    assert set(t) == {"expected", "actual", "prevented_potential"}
    assert (t["actual"], t["expected"], t["prevented_potential"]) == (
        300_000,
        1_620_000,
        rep["prevented"]["total"],
    )
    assert "합치지 않아요" in rep["separation_note"]
    assert rep["basis"]["as_of"] == "2026-12-31" and rep["basis"]["sources"]


def test_duplicate_receipts_are_counted_once(ctx):
    client, store = ctx
    cid = _setup_asked(client)
    payload = {
        "response": "partial",
        "received_amount": 300_000,
        "at": "2026-12-26T11:00:00+09:00",
    }
    assert client.post(f"/api/cases/{cid}/refund-check", json=payload).status_code == 200
    # 같은 응답을 다시 눌러도(금액·날짜 같음) 한 번만
    assert client.post(f"/api/cases/{cid}/refund-check", json=payload).status_code == 200
    # 같은 client_request_id 재전송도 한 번만 (다른 금액이어도 같은 요청 id 면 같은 응답)
    rid = "req-dup-0001"
    first = client.post(
        f"/api/cases/{cid}/refund-check",
        json={**payload, "received_amount": 100_000, "client_request_id": rid},
    )
    again = client.post(
        f"/api/cases/{cid}/refund-check",
        json={**payload, "received_amount": 100_000, "client_request_id": rid},
    )
    assert first.status_code == 200 and again.status_code == 200
    rep = mr.build_report(store, month="2026-12", as_of=date(2026, 12, 31))
    assert rep["actual"]["total"] == 400_000 and rep["actual"]["count"] == 2
    assert rep["expected"]["total"] == 1_520_000


def test_months_are_separate_and_empty_user_store_has_no_fake_numbers(ctx):
    client, store = ctx
    cid = _setup_asked(client)
    client.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "partial", "received_amount": 300_000, "at": "2026-12-26T11:00:00+09:00"},
    )
    dec = mr.build_report(store, month="2026-12", as_of=date(2026, 12, 31))
    assert dec["actual"]["total"] == 300_000
    # 남은 금액에 새 예정일(2027-01-10) → 1월에 받음
    client.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2027-01-10"})
    tick = client.post("/api/passes/refund-checks", json={"as_of": "2027-01-11T09:00:00+09:00"})
    assert tick.json()["count"] == 1
    done = client.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "received", "at": "2027-01-11T10:00:00+09:00"},
    )
    assert done.status_code == 200, done.text
    jan = mr.build_report(store, month="2027-01", as_of=date(2027, 1, 31))
    assert jan["actual"]["total"] == 1_620_000 and jan["actual"]["count"] == 1
    assert jan["actual"]["items"][0]["kind"] == "refund_final"
    assert jan["expected"]["total"] == 0 and jan["expected"]["items"] == []
    # 12월 리포트는 그대로 (스냅샷)
    dec_again = client.get("/api/reports/monthly/2026-12").json()
    assert dec_again["actual"]["total"] == 300_000

    # 다른 사용자(빈 저장소) → 숫자를 지어내지 않는다
    empty = mr.build_report(InMemoryStore(), month="2026-12", as_of=date(2026, 12, 31), save=False)
    assert empty["actual"]["items"] == [] and empty["actual"]["total"] == 0
    assert empty["expected"]["items"] == [] and empty["expected"]["total"] == 0
    assert empty["prevented"]["items"] == [] and empty["prevented"]["total"] == 0
    assert empty["actual"]["confirmed"] is True  # 실제 수령액은 확인된 것만 모은다


def test_report_api_generate_list_get_and_pdf_download(ctx):
    client, store = ctx
    cid = _setup_asked(client)
    client.post(
        f"/api/cases/{cid}/refund-check",
        json={"response": "partial", "received_amount": 300_000, "at": "2026-12-26T11:00:00+09:00"},
    )
    gen = client.post("/api/reports/monthly/generate", json={"month": "2026-12"})
    assert gen.status_code == 201 and gen.json()["actual"]["total"] == 300_000
    listing = client.get("/api/reports/monthly").json()
    assert listing["count"] == 1 and listing["items"][0]["month"] == "2026-12"
    assert listing["items"][0]["totals"]["actual"] == 300_000
    # 저장된 리포트
    got = client.get("/api/reports/monthly/2026-12").json()
    assert got["month"] == "2026-12" and "expected" in got
    # 잘못된 달
    assert client.get("/api/reports/monthly/2026-13").status_code == 422
    assert (
        client.post("/api/reports/monthly/generate", json={"month": "12-2026"}).status_code == 422
    )

    pdf = client.get("/api/reports/monthly/2026-12/pdf")
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert "ttedon-monthly-2026-12.pdf" in pdf.headers["content-disposition"]
    assert pdf.headers["cache-control"] == "no-store"
    assert pdf.content[:5] == b"%PDF-" and len(pdf.content) > 5_000
