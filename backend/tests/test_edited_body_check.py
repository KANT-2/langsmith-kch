"""고친 요청서 본문 재검증 (UI-08, 1222): 원래 본문의 검증된 금액이 빠지거나
확인되지 않은 금액이 들어가면 승인하지 않는다. 고친 본문이 금액을 그대로 담으면 승인된다."""

import pytest

from app.approval.body_check import amounts
from app.main import app
from tests.test_flow import client, drafts, notice  # noqa: F401  (fixture 재사용)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("1,600,000원의 지급 거절", {1_600_000}),
        ("160만 원", {1_600_000}),
        ("160만원과 192만 원", {1_600_000, 1_920_000}),
        ("1억 2천만 원", {120_000_000}),
        ("12월 15일, 남은 32회, 승인번호 12345678", set()),
    ],
)
def test_amount_forms(text, want):
    assert amounts(text) == want


def _edit(client, draft_id, body):  # noqa: F811
    r = client.put(f"/api/drafts/{draft_id}", json={"body": body})
    assert r.status_code == 201, r.text
    return r.json()


def test_edit_that_drops_verified_amount_is_not_approvable(client):  # noqa: F811
    app.state.allow_incomplete = False
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["card_company"]
    assert "1,600,000원" in d["body"]
    edited = _edit(client, d["draft_id"], "승인번호를 기입했어요.")
    r = client.post(f"/api/drafts/{edited['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert any("1,600,000원" in x for x in r.json()["info_issues"])
    assert client.get("/api/outbox").json() == []


def test_edit_with_unverified_amount_is_not_approvable(client):  # noqa: F811
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    edited = _edit(client, d["draft_id"], d["body"].replace("1,920,000원", "2,500,000원"))
    r = client.post(f"/api/drafts/{edited['draft_id']}/approve")
    assert r.status_code == 409
    issues = r.json()["info_issues"]
    assert any("1,920,000원" in x for x in issues) and any("2,500,000원" in x for x in issues)


def test_edit_keeping_amount_in_other_wording_is_approvable(client):  # noqa: F811
    app.state.allow_incomplete = False
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    edited = _edit(
        client, d["draft_id"], "계약 해지와 함께 받지 못한 수업 금액 192만 원 환급을 부탁드립니다."
    )
    # 두 번 고쳐도 원래(작성기) 본문 기준으로 대조한다
    again = _edit(client, edited["draft_id"], edited["body"] + " 회신 부탁드립니다.")
    r = client.post(f"/api/drafts/{again['draft_id']}/approve")
    assert r.status_code == 200, r.text
    assert len(client.get("/api/outbox").json()) == 1
