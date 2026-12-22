"""고친 요청서 본문 재검증 (UI-08, 1222): 원래 본문의 검증된 금액이 빠지거나
확인되지 않은 금액이 들어가면 승인하지 않는다. 고친 본문이 금액을 그대로 담으면 승인된다."""

import pytest

from app.approval.body_check import amounts, edited_body_issues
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


def _facts_fixture(body: str):
    from app.schemas import Draft, DraftOrigin, Route, VersionSnapshot

    snap = VersionSnapshot(notice_hash="h", latest_notice_id="n", contract_version=1, pass_hash="p")
    root = Draft(
        draft_id="d0",
        case_id="c",
        route=Route.BUSINESS,
        title="t",
        body=body,
        snapshot=snap,
        created_at="2026-12-22T09:00:00+09:00",
    )

    class Store:
        drafts = {"d0": root}

        def get_draft(self, draft_id):
            return self.drafts.get(draft_id)

    def edited(new_body: str):
        row = root.model_copy(
            update={
                "draft_id": "d1",
                "origin": DraftOrigin.USER_EDIT,
                "supersedes_draft_id": "d0",
                "body": new_body,
            }
        )
        Store.drafts["d1"] = row
        return edited_body_issues(Store(), row)

    return edited, root


def test_facts_extracts_counts_dates_percent():
    from app.approval.body_check import facts

    assert facts("남은 32회, 12월 15일, 50%, 2026-12-25") == {
        "32회",
        "12월15일",
        "50%",
        "2026-12-25",
    }
    assert facts("1,600,000원 · 192만 원") == set()


def test_edit_that_drops_or_tampers_a_fact_is_not_approvable():
    edited, _ = _facts_fixture("남은 수업 32회, 12월 15일까지 1,920,000원 환급을 요청합니다.")
    assert edited("남은 수업 32회, 12월 15일까지 192만 원 환급을 요청합니다.") == []  # 같은 사실
    dropped = edited("남은 수업 횟수와 금액 192만 원 환급을 요청합니다.")
    assert any("32회" in x and "없어요" in x for x in dropped)
    assert any("12월15일" in x and "없어요" in x for x in dropped)
    tampered = edited("남은 수업 99회, 12월 20일까지 192만 원 환급을 요청합니다.")
    assert any("확인되지 않은 사실 99회" in x for x in tampered)
    assert any("확인되지 않은 사실 12월20일" in x for x in tampered)
    assert any("32회" in x and "없어요" in x for x in tampered)


def test_edit_that_claims_an_unverified_identifier_is_not_approvable():
    edited, _ = _facts_fixture("6회 수업 1,920,000원 환급을 요청합니다.")
    issues = edited("승인번호를 기입했으니 6회 수업 1,920,000원 환급을 요청합니다.")
    assert any("승인번호" in x and "확인되지 않은 정보" in x for x in issues)
    assert edited("6회 수업 1,920,000원 환급을 요청합니다.") == []
