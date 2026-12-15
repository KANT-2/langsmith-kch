"""공지 → 사건 → 요청서 → 승인·거절 흐름 (가짜 파이프라인 + 메모리 저장소)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.approval.store import InMemoryStore
from app.main import app
from app.schemas import Pass

FIX = Path(__file__).parent / "fixtures"
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."


def user(pass_id: str, **changes) -> Pass:
    data = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    data["pass_id"] = pass_id
    for path, value in changes.items():
        *head, last = path.split("__")
        node = data
        for k in head:
            node = node[k]
        node[last] = value
    return Pass.model_validate(data)


@pytest.fixture
def client():
    store = InMemoryStore()
    for p in (
        user("pass-a"),
        user(
            "pass-b", payment__installment={"months": 2, "paid_count": 2, "next_billing_on": None}
        ),
        user("pass-d", usage__used_sessions=40),
        user("pass-x", contract__total_sessions=None),
    ):
        store.passes[p.pass_id] = p
    app.state.store, app.state.step_delay = store, 0
    with TestClient(app) as c:
        yield c


def notice(c: TestClient, body: str = CLOSURE, pass_id: str = "pass-a", **kw) -> dict:
    r = c.post("/api/notices", json={"pass_id": pass_id, "body": body, **kw})
    assert r.status_code == 202, r.text
    acc = r.json()
    case = c.get(acc["case_url"])
    assert case.status_code == 200, case.text
    return {**acc, "case": case.json()}


def drafts(c: TestClient, case_id: str) -> dict[str, dict]:
    return {d["route"]: d for d in c.get(f"/api/cases/{case_id}/drafts").json()}


def test_s01_user_a_action_with_two_amounts_and_two_drafts(client):
    case = notice(client)["case"]
    assert case["decision"] == "ACTION"
    m = case["money"]
    assert (m["unused_value"], m["remaining_installment_principal"]) == (1_920_000, 1_600_000)
    assert m["remaining_sessions"] == 32 and m["next_billing_on"] == "2026-12-25"
    assert set(drafts(client, case["case_id"])) == {"card_company", "business"}
    # 보증 not_stated → 경로 제외 + 확인 항목 (판정은 ACTION 유지)
    assert {"route": "guarantor", "reason": "계약서에 선수금 보증 기재가 없어요"} in case[
        "excluded_routes"
    ]
    assert any("보증" in x for x in case["checklist"])


def test_user_b_fully_paid_excludes_card_route(client):
    case = notice(client, pass_id="pass-b")["case"]
    assert case["decision"] == "ACTION"
    assert set(drafts(client, case["case_id"])) == {"business"}
    assert case["money"]["remaining_installment_principal"] == 0
    assert any(e["route"] == "card_company" for e in case["excluded_routes"])


def test_user_d_no_remaining_is_silent(client):
    case = notice(client, pass_id="pass-d")["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["no_remaining_sessions"])


def test_s02_duplicate_notice_is_silent_and_keeps_pending_draft(client):
    first = notice(client)
    dup = notice(client, channel="sms")["case"]
    assert (dup["decision"], dup["reasons"]) == ("SILENT", ["duplicate_notice"])
    assert dup["draft_ids"] == []
    d = drafts(client, first["case"]["case_id"])["business"]
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200


def test_s03_correction_invalidates_pending_draft_and_points_to_new_case(client):
    first = notice(client)
    old = drafts(client, first["case"]["case_id"])["card_company"]
    fix = notice(
        client,
        body="정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.",
        corrects_notice_id=first["notice_id"],
    )["case"]
    assert fix["supersedes_case_id"] == first["case"]["case_id"]
    assert "correction_received" in fix["reasons"] and "successor" in fix["routes"]

    r = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert r.status_code == 409
    body = r.json()
    assert body["error"] == "stale" and body["new_case_id"] == fix["case_id"]
    assert body["draft"]["status"] == "invalidated"
    assert client.get("/api/outbox").json() == []


def test_s03_state_change_after_draft_invalidates_on_approve(client):
    first = notice(client)
    d = drafts(client, first["case"]["case_id"])["business"]
    app.state.store.passes["pass-a"].usage.used_sessions = 9  # 그 사이 한 번 더 이용
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "stale"


def test_s06_double_approve_saves_exactly_one(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    r1 = client.post(f"/api/drafts/{d['draft_id']}/approve")
    r2 = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["status"] == r2.json()["status"] == "mock_sent"
    assert [o["draft_id"] for o in client.get("/api/outbox").json()] == [d["draft_id"]]


def test_s07_reject_sends_nothing_and_cannot_be_approved(client):
    d = drafts(client, notice(client)["case"]["case_id"])["card_company"]
    assert client.post(f"/api/drafts/{d['draft_id']}/reject").json()["status"] == "rejected"
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "rejected"
    assert client.get("/api/outbox").json() == []


def test_reject_after_sent_is_conflict(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    client.post(f"/api/drafts/{d['draft_id']}/approve")
    r = client.post(f"/api/drafts/{d['draft_id']}/reject")
    assert r.status_code == 409 and r.json()["error"] == "already_sent"


def test_edit_creates_new_draft_and_old_one_is_stale(client):
    case_id = notice(client)["case"]["case_id"]
    old = drafts(client, case_id)["business"]
    r = client.put(
        f"/api/drafts/{old['draft_id']}", json={"body": "계약 해지와 환급을 요청합니다."}
    )
    assert r.status_code == 201
    new = r.json()
    assert new["origin"] == "user_edit" and new["supersedes_draft_id"] == old["draft_id"]
    assert drafts(client, case_id)["business"]["draft_id"] == new["draft_id"]
    stale = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert stale.status_code == 409 and stale.json()["new_draft_id"] == new["draft_id"]
    assert client.post(f"/api/drafts/{new['draft_id']}/approve").status_code == 200


@pytest.mark.parametrize(
    ("text", "error"), [("환불 보장 요청", "banned_words"), ("  ", "invalid_body")]
)
def test_edit_rejects_bad_body(client, text, error):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    r = client.put(f"/api/drafts/{d['draft_id']}", json={"body": text})
    assert r.status_code == 422 and r.json()["error"] == error


def test_rumor_is_hold_and_missing_counts_is_hold(client):
    rumor = notice(client, body="연남점 폐업한대요")["case"]
    assert (rumor["decision"], rumor["reasons"]) == ("HOLD", ["missing_notice_source"])
    missing = notice(client, pass_id="pass-x")["case"]
    assert (missing["decision"], missing["reasons"]) == ("HOLD", ["missing_contract_info"])
    assert missing["draft_ids"] == [] and missing["checklist"]


def test_short_suspension_is_silent(client):
    case = notice(client, body="인테리어 공사로 2주간 휴업합니다.")["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["short_suspension_no_impact"])


def test_sse_streams_all_steps_then_done(client):
    acc = notice(client)
    with client.stream("GET", acc["stream_url"]) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        names = [ln.removeprefix("event: ") for ln in r.iter_lines() if ln.startswith("event: ")]
    assert names == [
        "event.received",
        "precheck.done",
        "contract.read",
        "rules.search",
        "verify.done",
        "draft.ready",
        "case.done",
    ]


def test_polling_running_and_unknown(client):
    app.state.store.runs["case-running"] = ("running", "")
    r = client.get("/api/cases/case-running")
    assert r.status_code == 202 and r.json()["status"] == "running"
    assert client.get("/api/cases/nope").status_code == 404
    assert client.post("/api/drafts/nope/approve").status_code == 404
