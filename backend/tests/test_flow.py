"""공지 → 사건 → 요청서 → 승인·거절 흐름 (가짜 파이프라인 + 메모리 저장소)."""

import asyncio
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import stream as stream_api
from app.api.deps import get_store
from app.approval import service
from app.approval.store import InMemoryStore, new_id, now
from app.graph import notice_graph
from app.main import app
from app.schemas import DraftStatus, Notice, Pass, ProgressEvent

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
    # 세션 대신 이 저장소를 쓴다 (세션 격리 자체는 test_session.py)
    app.dependency_overrides[get_store] = lambda: store
    app.state.store, app.state.step_delay = store, 0
    app.state.allow_incomplete = True  # 가짜 파이프라인 요청서는 근거가 비어 있다
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_store, None)


def notice(c: TestClient, body: str = CLOSURE, pass_id: str = "pass-a", **kw) -> dict:
    payload = {"pass_id": pass_id, "body": body, "source_trust": "official", **kw}
    r = c.post("/api/notices", json=payload)
    assert r.status_code == 202, r.text
    acc = r.json()
    case = c.get(acc["case_url"])
    assert case.status_code == 200, case.text
    return {**acc, "case": case.json()}


def drafts(c: TestClient, case_id: str) -> dict[str, dict]:
    return {d["route"]: d for d in c.get(f"/api/cases/{case_id}/drafts").json()}


def test_explicit_retraction_holds_and_invalidates_old_request(client):
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    fix = notice(
        client,
        body="연남점은 폐업하지 않습니다. 정상 운영합니다.",
        corrects_notice_id=first["notice_id"],
    )["case"]
    assert fix["decision"] == "HOLD"
    response = client.post(f"/api/drafts/{old['draft_id']}/approve")
    assert response.status_code == 409
    assert response.json()["error"] == "stale"
    assert response.json()["new_case_id"] == fix["case_id"]
    assert client.get("/api/outbox").json() == []


@pytest.mark.parametrize("target", ["missing", "another_pass", ""])
def test_invalid_correction_does_not_replace_pending_drafts(client, target):
    first = notice(client)
    old = drafts(client, first["case_id"])["business"]
    if target == "another_pass":
        target = notice(client, pass_id="pass-b")["notice_id"]
    response = client.post(
        "/api/notices",
        json={"pass_id": "pass-a", "body": "정정합니다.", "corrects_notice_id": target},
    )
    assert response.status_code == 404
    assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "pending_approval"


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


# --- 리뷰 004 반례 ---

CORRECTION = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."


def _accept(store: InMemoryStore, body: str, **kw) -> tuple[str, str]:
    n = Notice(
        notice_id=new_id("notice"),
        business_id="biz-a-yeonnam",
        channel="manual",
        received_at=now(),
        body=body,
        **kw,
    )
    return n.notice_id, store.accept_notice(n, "pass-a")


@pytest.mark.parametrize("inject_after", [0.05, 0.25])  # 기준 공지 등록 전 / 후
def test_r004_1_old_notice_finishing_late_cannot_produce_sendable_draft(inject_after):
    """옛 공지 처리가 멈춘 사이 정정 공지가 먼저 끝나도, 옛 공지로 보낼 요청서가 없어야 한다."""
    store = InMemoryStore()
    store.passes["pass-a"] = user("pass-a")

    async def scenario():
        old_n, old_c = _accept(store, CLOSURE)
        new_n, new_c = _accept(store, CORRECTION, corrects_notice_id=old_n)
        old_task = asyncio.create_task(notice_graph.run(store, old_c, old_n, "pass-a", 0.1))
        await asyncio.sleep(inject_after)
        await notice_graph.run(store, new_c, new_n, "pass-a", 0)
        await old_task
        return old_c, new_c

    old_c, new_c = asyncio.run(scenario())
    assert store.relevant_notice["pass-a"] == store.cases[new_c].notice_id
    for d in store.drafts.values():
        if d.case_id == old_c:
            with pytest.raises(service.StaleDraft):
                service.approve(store, d.draft_id, allow_incomplete=True)
    assert store.outbox == {}
    new_drafts = [d for d in store.drafts.values() if d.case_id == new_c]
    assert new_drafts and all(d.status == DraftStatus.PENDING_APPROVAL for d in new_drafts)


def test_r004_1_approve_while_new_notice_is_processing_is_busy(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    store = app.state.store
    _accept(store, CORRECTION)  # 접수만 되고 아직 처리 전
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "busy"
    assert client.get("/api/outbox").json() == []


def test_r004_2_unrelated_notice_keeps_pending_drafts(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    price = notice(client, body="1월부터 1회 이용료가 7만 원으로 오릅니다.")["case"]
    assert price["decision"] == "SILENT"
    assert client.get(f"/api/drafts/{d['draft_id']}").json()["status"] == "pending_approval"
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200


def test_r004_3_explicit_other_branch_is_silent(client):
    """SILENT(다른 지점)은 공지의 지점 칸(branch_text)처럼 구조화된 근거가 있을 때만."""
    case = notice(client, branch_text="강남점")["case"]
    assert (case["decision"], case["reasons"]) == ("SILENT", ["other_branch"])


@pytest.mark.parametrize(
    "body",
    [
        "시설 문제점으로 12월 15일부로 운영을 종료합니다.",  # 리뷰 004 라운드 2 반례
        "A필라테스연남점입니다. 12월 15일부로 운영을 종료합니다.",  # 업체명·지점 붙여 씀
        "A필라테스 시설 문제점으로 12월 15일부로 운영을 종료합니다.",  # 라운드 3 반례
        "A필라테스 문제점으로 12월 15일부로 운영을 종료합니다.",  # 업체명 바로 뒤 일반 낱말
        "전 지점 12월 15일부로 운영을 종료합니다.",  # '지점'은 특정 지점이 아님
    ],
)
def test_r004_r2_words_ending_in_jeom_are_not_other_branch(client, body):
    case = notice(client, body=body)["case"]
    assert case["decision"] == "ACTION", (body, case["reasons"])


def test_r004_3_same_branch_named_or_unnamed_is_action(client):
    assert notice(client, branch_text="연남 점")["case"]["decision"] == "ACTION"
    assert (
        notice(client, pass_id="pass-b", body="12월 15일부로 운영 종료합니다.")["case"]["decision"]
        == "ACTION"
    )


def test_r004_4_draft_without_citations_cannot_be_approved_by_default(client):
    app.state.evidence = None  # 근거 검색 없이 만든 요청서 (인용 없음)
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    app.state.allow_incomplete = False
    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert r.json()["missing_info"] and client.get("/api/outbox").json() == []


def test_r004_5_sse_timeout_sends_progress_event_shape(client, monkeypatch):
    monkeypatch.setattr(stream_api, "TIMEOUT_S", 0.3)
    _, case_id = _accept(app.state.store, CLOSURE)  # 처리되지 않고 running으로 남음
    with client.stream("GET", f"/api/cases/{case_id}/stream") as r:
        lines = [ln for ln in r.iter_lines() if ln.startswith(("event: ", "data: "))]
    assert lines[-2] == "event: case.error"
    ev = ProgressEvent.model_validate_json(lines[-1].removeprefix("data: "))
    assert ev.case_id == case_id and ev.step == "case.error"


def test_s06_concurrent_approve_threads_save_one(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    store, results = app.state.store, []

    def click():
        results.append(service.approve(store, d["draft_id"], allow_incomplete=True).status)

    threads = [threading.Thread(target=click) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert set(results) == {DraftStatus.MOCK_SENT} and len(store.outbox) == 1


@pytest.mark.parametrize(
    "body",
    [
        "강남점 12월 15일부로 운영을 종료합니다.",
        "본점은 12월 15일부로 운영을 종료합니다.",
        "A필라테스 강남점은 12월 15일부로 운영을 종료합니다.",  # 라운드 4: 본문만으로 단정 안 함
        "A필라테스강남점은 12월 15일부로 운영을 종료합니다.",
    ],
)
def test_r004_r3_other_branch_name_in_body_is_hold(client, body):
    """본문에서 다른 지점 같은 낱말 → 확인 요청(HOLD), 요청서 없음. SILENT 아님."""
    case = notice(client, body=body)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["branch_unclear"])
    assert case["checklist"] and case["draft_ids"] == []


def test_r004_r3_unclear_branch_does_not_invalidate_pending_draft(client):
    first = notice(client)["case"]
    d = drafts(client, first["case_id"])["business"]
    assert (
        notice(client, body="강남점 12월 20일부로 운영을 종료합니다.")["case"]["decision"] == "HOLD"
    )
    assert client.get(f"/api/drafts/{d['draft_id']}").json()["status"] == "pending_approval"


@pytest.mark.parametrize(
    "body",
    [
        # 12/17 팀 리뷰 반례: 둘 다 요청서 2개가 생기던 공지
        "A필라테스 강남점은 12월 15일부로 운영을 종료합니다. 연남점은 정상 운영합니다.",
        "A필라테스 신연남점 12월 15일부로 운영을 종료합니다.",
        "신연남점 12월 15일부로 운영을 종료합니다.",
        "A필라테스신연남점 12월 15일부로 운영을 종료합니다.",
        "A필라테스 연남점과 강남점 모두 12월 15일부로 운영을 종료합니다.",  # 글자로는 못 가림
    ],
)
def test_team_review_other_branch_with_mine_or_lookalike_is_hold(client, body):
    """다른 지점이 함께 적혀 있거나 이름이 비슷한 지점(신연남점) → 요청서 없이 확인 질문."""
    case = notice(client, body=body)["case"]
    assert (case["decision"], case["reasons"]) == ("HOLD", ["branch_unclear"]), body
    assert case["draft_ids"] == []


@pytest.mark.parametrize(
    "body",
    [
        "A필라테스 연남점은 12월 15일부로 운영을 종료합니다.",
        "연남점 12월 15일부로 운영을 종료합니다. 전 지점 회원님께 안내드립니다.",
    ],
)
def test_team_review_only_my_branch_is_action(client, body):
    case = notice(client, body=body)["case"]
    assert case["decision"] == "ACTION" and len(case["draft_ids"]) == 2, body


@pytest.mark.parametrize("word", ["보완점", "기준점", "논점", "착안점", "가맹점"])
def test_r004_r4_body_words_never_become_silent(client, word):
    """라운드 4 반례: 목록에 없는 '…점' 낱말이 와도 SILENT(내 공지 놓침)로 가지 않는다."""
    body = f"A필라테스 {word} 확인 후 12월 15일부로 운영을 종료합니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] in ("ACTION", "HOLD") and "other_branch" not in case["reasons"]
