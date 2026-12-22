"""B. OCR과 증빙 자동 연결 — 후보 연결·신뢰도·확인/해제/수정·충돌·재검증·중복·다중 페이지 한도."""

from __future__ import annotations

import pytest

from app.main import app
from app.p0b import ocr_guard
from app.passes.ocr import OCR_RECOGNIZED, ParsedDocument
from tests._v15_helpers import (
    CONTRACT_TEXT,
    RECEIPT_TEXT,
    client_for,
    connect_google,
    make_pdf,
)
from tests.test_flow import notice, user


@pytest.fixture
def ctx():
    passes = [
        user("pass-a"),
        user(
            "pass-c",
            business__name="C요가",
            business__branch="망원점",
            business__biz_reg_no="000-00-00003",
            contract__product_name="10회 수강권",
            contract__total_sessions=10,
            contract__price=500000,
            contract__signed_on="2026-12-01",
            payment__amount=500000,
            payment__paid_on="2026-12-01",
            payment__method="bank_transfer",
            payment__installment=None,
            usage__used_sessions=1,
        ),
    ]
    with client_for(passes) as (c, store):
        yield c, store


def _upload(client, text, name="doc.pdf"):
    r = client.post(
        "/api/passes/intake/uploads",
        files={"file": (name, make_pdf([text]), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_contract_upload_auto_links_with_basis_and_confidence(ctx):
    client, store = ctx
    _upload(client, CONTRACT_TEXT, "contract.pdf")
    items = client.get("/api/evidence-items").json()["items"]
    assert len(items) == 1
    ev = items[0]
    assert ev["kind"] == "contract" and ev["source"] == "upload"
    assert ev["status"] == "linked" and ev["pass_id"] == "pass-a"
    assert ev["linked_by"] == "auto" and ev["confidence"] >= 0.75
    fields = {b["field"] for b in ev["basis"] if b["matched"]}
    assert {"business_name", "signed_on", "amount", "total_sessions"} <= fields
    # 자동 연결 근거·신뢰도가 연결 문서에도 남는다
    link = store.get_doc("evidence_link", ev["evidence_id"])[1]
    assert link["confidence"] == ev["confidence"] and link["basis"]
    # 연결 이력
    assert [h["action"] for h in ev["history"]][0] == "linked"


def test_receipt_same_structure_and_duplicate_prevented(ctx):
    client, store = ctx
    _upload(client, CONTRACT_TEXT, "contract.pdf")
    first = _upload(client, RECEIPT_TEXT, "receipt.pdf")
    items = [i for i in client.get("/api/evidence-items").json()["items"] if i["kind"] == "receipt"]
    assert len(items) == 1 and items[0]["pass_id"] == "pass-a"
    # 같은 내용을 다시 등록하면 중복으로 만들지 않는다
    r = client.post("/api/evidence-items", json={"intake_id": first["intake_id"]})
    assert r.status_code == 201 and r.json()["duplicate"] is True
    items = [i for i in client.get("/api/evidence-items").json()["items"] if i["kind"] == "receipt"]
    assert len(items) == 1


def test_unclear_evidence_waits_for_confirmation_then_confirm_unlink_relink(ctx):
    client, store = ctx
    # 업체명만 같은 증빙 → 신뢰도 낮음 → needs_confirmation
    r = client.post(
        "/api/evidence-items",
        json={
            "kind": "sms",
            "identifiers": {"business_name": "A필라테스"},
            "text": "A필라테스에서 문자 온 내용",
            "filename": "sms.txt",
        },
    )
    assert r.status_code == 201, r.text
    ev = r.json()
    assert ev["status"] == "needs_confirmation" and ev["pass_id"] == "pass-a"
    assert ev["confidence"] == 0.30
    pe = client.get("/api/passes/pass-a/evidence").json()
    assert pe["linked_count"] == 0 and pe["pending_confirmation_count"] == 1

    confirmed = client.post(f"/api/evidence-items/{ev['evidence_id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    c = confirmed.json()
    assert c["status"] == "linked" and c["pass_id"] == "pass-a" and c["linked_by"] == "user"
    pe = client.get("/api/passes/pass-a/evidence").json()
    assert pe["linked_count"] == 1 and pe["pending_confirmation_count"] == 0

    # 연결 해제 (증빙은 남고 이력 보존)
    unlinked = client.post(f"/api/evidence-items/{ev['evidence_id']}/unlink").json()
    assert unlinked["status"] == "unlinked" and unlinked["pass_id"] is None
    assert [h["action"] for h in unlinked["history"]] == [
        "needs_confirmation",
        "confirmed",
        "unlinked",
    ]
    assert client.get("/api/passes/pass-a/evidence").json()["linked_count"] == 0

    # 다른 이용권으로 수정 연결
    relinked = client.post(
        f"/api/evidence-items/{ev['evidence_id']}/relink", json={"pass_id": "pass-c"}
    )
    assert relinked.status_code == 200, relinked.text
    rl = relinked.json()
    assert rl["status"] == "linked" and rl["pass_id"] == "pass-c" and rl["linked_by"] == "user"
    # 다른 업체라 충돌이 표시된다
    assert any(cf["field"] == "business_name" for cf in rl["conflicts"]) or rl["confidence"] < 0.4
    assert client.get("/api/passes/pass-c/evidence").json()["linked_count"] == 1

    # 없는 증빙·이용권은 404
    assert client.post("/api/evidence-items/evd-nope/confirm").status_code == 404
    assert (
        client.post(
            f"/api/evidence-items/{ev['evidence_id']}/relink", json={"pass_id": "nope"}
        ).status_code
        == 404
    )


def test_conflicts_marked_and_related_draft_revalidation_flagged(ctx):
    client, store = ctx
    case = notice(client)["case"]  # pass-a 운영 종료 공지 → 사건·요청서
    drafts = client.get(f"/api/cases/{case['case_id']}/drafts").json()
    pending = [d["draft_id"] for d in drafts if d["status"] == "pending_approval"]
    assert pending

    # 금액이 계약과 다른 영수증 → 금액 충돌 + 확인 대기
    r = client.post(
        "/api/evidence-items",
        json={
            "kind": "receipt",
            "identifiers": {
                "business_name": "A필라테스 연남점",
                "signed_on": "2026-09-20",
                "amount": 2000000,
                "total_sessions": 40,
            },
            "text": "영수증 2,000,000원",
            "filename": "receipt-wrong.pdf",
        },
    )
    ev = r.json()
    assert ev["status"] == "needs_confirmation"
    assert [c["field"] for c in ev["conflicts"]] == ["amount"]
    assert "2,000,000" in ev["conflicts"][0]["message"]

    confirmed = client.post(f"/api/evidence-items/{ev['evidence_id']}/confirm").json()
    assert confirmed["status"] == "linked" and confirmed["conflicts"]
    recheck = client.get("/api/passes/pass-a/evidence-recheck").json()
    assert recheck["needs_revalidation"] is True
    assert recheck["last_reason"] == "evidence_confirmed"
    assert recheck["conflicts"][0]["field"] == "amount"
    assert pending[0] in [d["draft_id"] for d in recheck["drafts"]]
    assert all(d["needs_revalidation"] for d in recheck["drafts"])
    assert recheck["drafts"][0]["conflict_fields"] == ["amount"]
    # 자동으로 사건·요청서를 바꾸지 않는다
    assert client.get(f"/api/drafts/{pending[0]}").json()["status"] == "pending_approval"
    # 해제하면 다시 검증 대상
    client.post(f"/api/evidence-items/{ev['evidence_id']}/unlink")
    recheck2 = client.get("/api/passes/pass-a/evidence-recheck").json()
    assert recheck2["last_reason"] == "evidence_unlinked"


def test_drive_import_creates_same_evidence_structure(ctx):
    client, store = ctx
    connect_google(client)
    r = client.post("/api/connectors/drive/import", json={"file_id": "drv-contract-a"})
    assert r.status_code == 201, r.text
    items = client.get("/api/evidence-items").json()["items"]
    drive_items = [i for i in items if i["source"] == "drive"]
    assert len(drive_items) == 1
    d = drive_items[0]
    assert d["kind"] == "contract" and d["pass_id"] == "pass-a"
    assert d["status"] == "linked" and d["source_ref"] == "drv-contract-a"
    assert d["intake_id"] == r.json()["intake_id"]


class _PaidParser:
    """유료 Vision 대역: 쪽 수만큼 실제로 읽은 것으로 돌려준다 (네트워크 없음)."""

    name = "openai_vision"
    external = False
    paid = True
    measured = True

    def __init__(self, pages: int = 3, text: str = CONTRACT_TEXT):
        self.pages = pages
        self.text = text

    def parse(self, data, content_type, filename):
        pages = [
            {
                "page": i + 1,
                "text": self.text if i == 0 else f"추가 쪽 {i + 1}",
                "source": "ocr",
                "ocr_status": OCR_RECOGNIZED,
                "engine": "openai_vision",
                "width": 595,
                "height": 842,
                "lines": [],
            }
            for i in range(self.pages)
        ]
        return ParsedDocument(
            text=self.text,
            fields={"business": {"name": "A필라테스", "branch": "연남점"}},
            parser="openai_vision",
            ocr_status=OCR_RECOGNIZED,
            engine="openai_vision",
            measured=True,
            pages=pages,
            model="test-vision",
        )


@pytest.mark.parametrize(
    ("daily", "pages", "expect"),
    [(2, 3, 429), (3, 3, 201), (1, 1, 201)],
)
def test_multipage_paid_ocr_charges_per_page_and_blocks_over_limit(ctx, daily, pages, expect):
    client, store = ctx
    old_parser = app.state.pass_parser
    old_limits = getattr(app.state, "ocr_limits", None)
    app.state.pass_parser = _PaidParser(pages=pages)
    app.state.ocr_limits = {"daily": daily, "monthly": 50, "cost_per_call_usd": 0.02}
    try:
        r = client.post(
            "/api/passes/intake/uploads",
            files={"file": ("multi.pdf", make_pdf([CONTRACT_TEXT]), "application/pdf")},
            data={"consent_external": "true"},
        )
    finally:
        app.state.pass_parser = old_parser
        app.state.ocr_limits = old_limits
    assert r.status_code == expect, r.text
    usage = client.get("/api/ocr/usage").json()
    if expect == 429:
        assert r.json()["error"] == "ocr_budget_exceeded" and r.json()["kind"] == "daily"
        # 1회만 차감되고 쪽 수 차감은 없었다 (부분 차감 없음) · 초안 저장 안 됨
        assert usage["day_calls"] == 1
        assert client.get("/api/evidence-items").json()["count"] == 0
    else:
        assert usage["day_calls"] == pages
        assert usage["est_cost_usd"] == pytest.approx(pages * 0.02)
        # 실제로 읽은 쪽 수만큼 기록
        items = client.get("/api/evidence-items").json()["items"]
        assert items[0]["page_count"] == pages
        assert ocr_guard.ocr_usage(store)["day_calls"] == pages
