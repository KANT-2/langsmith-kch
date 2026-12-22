"""E. 상대방 답변 기반 후속 관리 — 스레드 연결·추출/분류·신뢰·확인 반영·후속 요청서·재연결."""

from __future__ import annotations

import pytest

from app.connectors import tokens as conn_tokens
from app.v15 import replies as rp
from tests._v15_helpers import client_for, connect_google
from tests.test_flow import notice, user

OFFICIAL = {
    "sender": "A필라테스 연남점 <notice@a-pilates.example>",
    "authentication_results": "mx.google.com; dkim=pass header.i=@a-pilates.example; spf=pass",
}
FORGED = {"sender": "A필라테스 <manager@gmail.com>"}


@pytest.fixture
def ctx():
    with client_for([user("pass-a")]) as (c, store):
        yield c, store


def _sent_case(client) -> dict:
    case = notice(client)["case"]
    drafts = client.get(f"/api/cases/{case['case_id']}/drafts").json()
    d = next(x for x in drafts if x["route"] == "business")
    ap = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert ap.status_code == 200, ap.text
    sent = client.post(f"/api/drafts/{d['draft_id']}/sent")
    assert sent.status_code == 200, sent.text
    plan = client.put(
        f"/api/cases/{case['case_id']}/refund-plan",
        json={"expected_refund_on": "2026-12-25"},
    )
    assert plan.status_code == 200, plan.text
    return {**case, "draft_id": d["draft_id"], "plan": plan.json()}


# ---------------------------------------------------------------- 순수 규칙


def test_classify_reply_amounts_dates_rejection_and_no_reply():
    full = rp.classify_reply(
        "확인했습니다. 192만 원 환불해 드리겠습니다.", requested_amount=1_920_000
    )
    assert full["classification"] == "full_accept" and full["offered_amount"] == 1_920_000
    partial = rp.classify_reply(
        "사정상 1,620,000원까지만 환불해 드릴 수 있습니다.", requested_amount=1_920_000
    )
    assert partial["classification"] == "partial_accept"
    assert partial["offered_amount"] == 1_620_000
    rej = rp.classify_reply("환불은 어렵습니다.", requested_amount=1_920_000)
    assert rej["classification"] == "rejection" and rej["offered_amount"] is None
    dl = rp.classify_reply(
        "정리 후 2027년 1월 10일까지 환불해 드리겠습니다.", requested_amount=1_920_000
    )
    assert dl["classification"] == "deadline_change" and dl["date"] == "2027-01-10"
    assert rp.classify_reply(None)["classification"] == "no_reply"
    assert rp.classify_reply("", requested_amount=1_920_000)["classification"] == "no_reply"
    assert rp.classify_reply("음… 좀 더 생각해 볼게요")["classification"] == "unclear"


# ---------------------------------------------------------------- 스레드 연결·답변 접수


def test_link_thread_and_assess_partial_reply_without_changing_plan(ctx):
    client, store = ctx
    case = _sent_case(client)
    cid = case["case_id"]

    r = client.post("/api/replies/threads", json={"thread_id": "th-1", "case_id": cid})
    assert r.status_code == 201, r.text
    assert r.json()["case_id"] == cid and r.json()["pass_id"] == "pass-a"
    assert client.get("/api/replies/threads/th-1").json()["case_id"] == cid
    # 다른 사건에 이미 묶인 스레드 → 409
    case2 = notice(client, body="A필라테스 연남점 12월 20일부로 운영을 종료합니다.")["case"]
    conflict = client.post(
        "/api/replies/threads", json={"thread_id": "th-1", "case_id": case2["case_id"]}
    )
    assert conflict.status_code == 409 and conflict.json()["error"] == "thread_already_linked"
    # 없는 사건/연결 대상 없음
    assert (
        client.post(
            "/api/replies/threads", json={"thread_id": "th-x", "case_id": "nope"}
        ).status_code
        == 404
    )
    assert client.post("/api/replies/threads", json={"thread_id": "th-y"}).status_code == 422

    r = client.post(
        "/api/replies",
        json={
            "message_id": "msg-1",
            "thread_id": "th-1",
            "text": (
                "안녕하세요. 사정상 30만 원까지만 환불해 드릴 수 있습니다. "
                "다음 주에 입금하겠습니다."
            ),
            "subject": "Re: 운영 종료 관련 환불 요청",
            **OFFICIAL,
        },
    )
    assert r.status_code == 201, r.text
    reply = r.json()
    assert reply["duplicate"] is False and reply["trusted"] is True
    assert reply["source_trust"] == "official"
    assert reply["classification"] == "partial_accept"
    assert reply["extracted"]["offered_amount"] == 300_000
    assert reply["request"]["amount"] == 1_920_000 and reply["request"]["source"] == "refund_check"
    assert reply["comparison"]["relation"] == "partial_agreed"
    assert reply["comparison"]["remaining_after"] == 1_620_000
    assert reply["status"] == "needs_confirmation" and reply["applied"] is False
    # 확인 전에는 계획 문서를 바꾸지 않는다
    plan = client.get(f"/api/cases/{cid}/refund-plan").json()
    assert plan["expected_refund_amount"] == 1_920_000
    assert plan["received_amount"] is None and plan["remaining_amount"] is None
    assert client.get(f"/api/cases/{cid}/settlement").json()["source"] == "refund_check"

    # 같은 message_id 는 한 번만 기록
    dup = client.post(
        "/api/replies",
        json={"message_id": "msg-1", "thread_id": "th-1", "text": "또 보냄", **OFFICIAL},
    ).json()
    assert dup["duplicate"] is True and len(client.get("/api/replies").json()["items"]) == 1

    # 확인 → 합의금이 계획 기준에 반영된다 (합의 30만 원, 받은 것 0, 남은 30만 원)
    conf = client.post("/api/replies/msg-1/confirm", json={"confirm": True})
    assert conf.status_code == 200, conf.text
    body = conf.json()
    assert body["status"] == "confirmed" and body["applied"] is True
    basis = client.get(f"/api/cases/{cid}/settlement").json()
    assert basis["source"] == "reply_settlement"
    # 일부 지급 약속이어도 기준 금액(192만)과 남은 금액은 그대로다
    assert basis["target_amount"] == 1_920_000 and basis["received_amount"] == 0
    assert basis["remaining_amount"] == 1_920_000
    assert basis["promised_amount"] == 300_000 and basis["final_settlement"] is False
    assert basis["settlement"]["remaining_after_agreement"] == 1_920_000
    # 다시 확인해도 이중 반영 없음
    again = client.post("/api/replies/msg-1/confirm", json={"confirm": True}).json()
    assert again["duplicate_confirm"] is True


def test_deadline_change_reply_updates_refund_plan_only_after_confirm(ctx):
    client, store = ctx
    case = _sent_case(client)
    cid = case["case_id"]
    client.post("/api/replies/threads", json={"thread_id": "th-d", "case_id": cid})
    r = client.post(
        "/api/replies",
        json={
            "message_id": "msg-d",
            "thread_id": "th-d",
            "text": "정리 후 2027년 1월 10일까지 환불해 드리겠습니다.",
            **OFFICIAL,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["classification"] == "deadline_change" and body["extracted"]["date"] == "2027-01-10"
    assert body["comparison"]["relation"] == "deadline_changed"
    assert client.get(f"/api/cases/{cid}/refund-plan").json()["expected_refund_on"] == "2026-12-25"

    conf = client.post("/api/replies/msg-d/confirm", json={"confirm": True})
    assert conf.status_code == 200, conf.text
    plan = client.get(f"/api/cases/{cid}/refund-plan").json()
    assert plan["expected_refund_on"] == "2027-01-10"
    assert plan["status"] == "waiting" and plan["expected_refund_amount"] == 1_920_000
    records = client.get("/api/records").json()
    assert any("환불 예정일 변경" in r["message"] for r in records)


def test_forged_source_and_mismatched_thread_are_not_applied(ctx):
    client, store = ctx
    case = _sent_case(client)
    cid = case["case_id"]
    client.post("/api/replies/threads", json={"thread_id": "th-f", "case_id": cid})
    r = client.post(
        "/api/replies",
        json={
            "message_id": "msg-forged",
            "thread_id": "th-f",
            "text": "30만 원 환불해 드리겠습니다.",
            **FORGED,
        },
    )
    assert r.status_code == 201, r.text
    forged = r.json()
    assert forged["trusted"] is False and forged["status"] == "flagged"
    assert any(any(k in w for k in ("위조", "인증", "개인 메일")) for w in forged["warnings"])
    assert any("반영하지 않았어요" in w for w in forged["warnings"])
    assert forged["applied"] is False
    bad = client.post("/api/replies/msg-forged/confirm", json={"confirm": True})
    assert bad.status_code == 409 and bad.json()["error"] == "untrusted_source"

    # 다른 사건에 연결된 스레드로 온 답변은 적용하지 않는다
    case2 = notice(client, body="A필라테스 연남점 12월 20일부로 운영을 종료합니다.")["case"]
    client.post("/api/replies/threads", json={"thread_id": "th-other", "case_id": case2["case_id"]})
    # 사건에 직접 case_id 로 붙여 다른 스레드에서 온 것처럼 넣어도, 스레드가 다른 사건이면 막는다
    mismatch = client.post(
        "/api/replies",
        json={
            "message_id": "msg-mis",
            "thread_id": "th-other",
            "case_id": cid,
            "text": "192만 원 전부 환불해 드리겠습니다.",
            **OFFICIAL,
        },
    ).json()
    assert mismatch["trusted"] is False
    assert mismatch["comparison"]["reason"] == "mismatched_thread"
    assert mismatch["applied"] is False

    # 사용자가 직접 붙여넣은 답변은 user_confirmed 로만 신뢰
    manual = client.post(
        "/api/replies",
        json={
            "message_id": "msg-manual",
            "thread_id": "th-f",
            "text": "192만 원 전부 환불해 드리겠습니다.",
            "source_trust": "user_confirmed",
        },
    ).json()
    assert manual["trusted"] is True and manual["source_trust"] == "user_confirmed"
    assert manual["classification"] == "full_accept"

    # 스레드 연결 없는 답변은 적용하지 않는다
    orphan = client.post(
        "/api/replies",
        json={"message_id": "msg-orphan", "text": "환불해 드리겠습니다.", **OFFICIAL},
    ).json()
    assert orphan["comparison"]["reason"] == "no_linked_case" and orphan["applied"] is False


def test_followup_request_prepared_as_pending_draft_only(ctx):
    client, store = ctx
    case = _sent_case(client)
    cid = case["case_id"]
    client.post("/api/replies/threads", json={"thread_id": "th-p", "case_id": cid})
    client.post(
        "/api/replies",
        json={
            "message_id": "msg-p",
            "thread_id": "th-p",
            "text": "30만 원만 환불해 드리겠습니다.",
            **OFFICIAL,
        },
    )
    client.post("/api/replies/msg-p/confirm", json={"confirm": True})
    outbox_before = len(client.get("/api/outbox").json())

    r = client.post(f"/api/cases/{cid}/followup-request")
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["created"] is True and out["status"] == "pending_approval"
    assert (
        out["outbox_written"] is False and out["draft"]["supersedes_draft_id"] == case["draft_id"]
    )
    # 승인 없이 발송함에 들어가지 않는다
    assert len(client.get("/api/outbox").json()) == outbox_before
    # 다시 눌러도 새 초안을 또 만들지 않는다
    again = client.post(f"/api/cases/{cid}/followup-request").json()
    assert again["created"] is False and again["draft"]["draft_id"] == out["draft"]["draft_id"]
    # 승인 대기 목록에 보인다
    drafts = client.get(f"/api/cases/{cid}/drafts").json()
    assert out["draft"]["draft_id"] in [d["draft_id"] for d in drafts]


def test_connector_token_expiry_reports_reconnect_required(ctx):
    client, store = ctx
    connect_google(client)
    state = client.get("/api/replies/connector-status").json()
    assert state["connected"] is True and state["needs_reauth"] is False
    conn_tokens.mark_reauth(store, "google", "refresh_failed")
    exp = client.get("/api/replies/connector-status").json()
    assert exp["connected"] is True and exp["needs_reauth"] is True
    assert exp["reauth_reason"] == "refresh_failed"
    assert exp["reconnect_url"] == "/api/connectors/google/connect"
    assert "다시 연결" in exp["message"]
