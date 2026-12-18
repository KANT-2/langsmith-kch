"""S17 API (TestClient). 가상 사용자 A: 미사용 192만 원, 업체 답변 12/18(금) "다음 주 금요일까지".

사례 → 테스트
  S17-A 예정일 지남 → test_s17a_tick_on_day_after_due
  S17-B 완료 뒤 같은 tick → test_s17b_after_completion_silent
  S17-C 모호한 날짜 → test_s17c_ambiguous_due_hold
  S17-D 부분 수령 / S17-I 전액 수령 → test_s17d_partial_then_s17i_full
  S17-E 기한 정정 (+ 정정 후 옛 tick 0건) → test_s17e_correction_kills_old_tick
  S17-F 같은 증빙 재등록 → test_s17f_same_evidence_silent
  S17-F' 이번 기한 이미 물어봄 → test_s17f2_already_asked_this_cycle
  S17-G 요청 미확인 → test_s17g_request_unconfirmed
  S17-H 금액 > 미사용 금액 → test_s17h_amount_over_unused
  S17-P 알림 끔 (A와 이 값만 다름) → test_s17p_reminder_off
"""

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.events.deadline import KST
from app.main import app
from app.refund.api import get_clock
from app.refund.store import InMemoryRefundRepository
from app.session import COOKIE, SessionCreateLimiter, SessionRegistry, owner_for

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 18, 10, tzinfo=KST)
TEXT = "회원님, 남은 금액 192만 원은 다음 주 금요일까지 환불해 드리겠습니다."


@pytest.fixture(autouse=True)
def repo():
    """테스트마다 새 세션 저장소 · 환불 원장. main.py처럼 세션 삭제 → 원장 삭제를 잇는다."""
    st = app.state
    old = st.sessions, st.session_limiter, st.refund_repo
    r = InMemoryRefundRepository()
    st.sessions = SessionRegistry(FIX, ttl_s=3600, max_sessions=100)
    st.session_limiter = SessionCreateLimiter(limit=1000, window_s=600)
    st.refund_repo = r
    st.sessions.add_drop_listener(r.drop)
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    yield r
    app.dependency_overrides.clear()
    st.sessions, st.session_limiter, st.refund_repo = old


def client() -> TestClient:
    """새 게스트. POST /api/session이 준 HttpOnly 쿠키를 그대로 쓴다."""
    c = TestClient(app)
    assert c.post("/api/session").status_code == 201
    return c


def test_conversation_preview_then_user_confirmation(repo):
    from app.schemas import Case, Decision, ReasonCode

    c = client()
    store = app.state.sessions.get(c.cookies[COOKIE])
    pass_id = next(iter(store.passes))
    store.cases["conversation-case"] = Case(
        case_id="conversation-case",
        pass_id=pass_id,
        notice_id="n1",
        decision=Decision.HOLD,
        reasons=[ReasonCode.MISSING_CONTRACT_INFO],
        summary="확인 필요",
        created_at=NOW,
    )
    body = {
        "text": "센터에서 12월 25일까지 90만 원 먼저 보내준대. 나머지는 모르겠어.",
        "message_date": "2026-12-18",
    }
    url = "/api/cases/conversation-case/refund-conversation"
    preview = c.post(url + "/preview", json=body)
    assert preview.status_code == 200
    assert preview.json()["amount"] == 900_000
    assert preview.json()["partial"] is True
    assert c.get("/api/refunds").json() == []
    saved = c.post(url, json=body)
    assert saved.status_code == 202, saved.text
    view = saved.json()["refund"]["refund"]
    assert view["status"] == "pending_review"
    assert view["request_confirmed"] is False
    assert view["amount"] is None
    rid = view["refund_id"]
    denied = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert denied.status_code == 409
    confirmed = c.post(
        f"/api/refunds/{rid}/confirm",
        json={
            "expected_terms_version": 1,
            "request_confirmed": True,
            "due_on": "2026-12-25",
            "amount": 1_920_000,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["refund"]["status"] == "active"
    other = client()
    assert other.post(url + "/preview", json=body).status_code == 404


def test_conversation_without_refund_does_not_create_candidate(repo):
    from app.schemas import Case, Decision, ReasonCode

    c = client()
    store = app.state.sessions.get(c.cookies[COOKIE])
    store.cases["c"] = Case(
        case_id="c",
        pass_id=next(iter(store.passes)),
        notice_id="n",
        decision=Decision.HOLD,
        reasons=[ReasonCode.MISSING_CONTRACT_INFO],
        summary="확인 필요",
        created_at=NOW,
    )
    body = {"text": "오늘은 날씨가 좋아요.", "message_date": "2026-12-18"}
    url = "/api/cases/c/refund-conversation"
    assert c.post(url + "/preview", json=body).json()["found"] is False
    assert c.post(url, json=body).status_code == 422
    assert c.get("/api/refunds").json() == []


def test_conversation_context_is_review_only_until_confirmation(repo):
    from app.schemas import Case, Decision, ReasonCode

    c = client()
    store = app.state.sessions.get(c.cookies[COOKIE])
    store.cases["ctx"] = Case(
        case_id="ctx",
        pass_id=next(iter(store.passes)),
        notice_id="n",
        decision=Decision.HOLD,
        reasons=[ReasonCode.MISSING_CONTRACT_INFO],
        summary="확인 필요",
        created_at=NOW,
    )
    context = {
        "amount_scope": "partial",
        "agreed_total": 1_920_000,
        "due_on": "2026-12-30",
        "payment_status": "received",
        "request_status": "requested",
    }
    url = "/api/cases/ctx/refund-conversation"
    result = c.post(
        url,
        json={
            "text": "센터가 12월 25일에 90만 원 먼저 준대요.",
            "message_date": "2026-12-18",
            "context": context,
        },
    )
    assert result.status_code == 202, result.text
    view = result.json()["refund"]
    assert view["refund"]["amount"] is None
    assert view["refund"]["due_on"] is None
    assert view["refund"]["request_confirmed"] is False
    assert view["confirmed_received"] == 0
    assert view["replies"][0]["conversation_context"] == context
    rid = view["refund"]["refund_id"]
    assert c.get(f"/api/refunds/{rid}").json()["replies"][0]["conversation_context"] == context
    ok = c.post(
        f"/api/refunds/{rid}/confirm",
        json={
            "expected_terms_version": 1,
            "request_confirmed": True,
            "due_on": context["due_on"],
            "amount": context["agreed_total"],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["refund"]["amount"] == 1_920_000
    assert ok.json()["confirmed_received"] == 0


def test_unresolved_conversation_can_be_saved_without_inventing_facts(repo):
    from app.schemas import Case, Decision, ReasonCode

    c = client()
    store = app.state.sessions.get(c.cookies[COOKIE])
    store.cases["unclear"] = Case(
        case_id="unclear",
        pass_id=next(iter(store.passes)),
        notice_id="n",
        decision=Decision.HOLD,
        reasons=[ReasonCode.MISSING_CONTRACT_INFO],
        summary="확인 필요",
        created_at=NOW,
    )
    result = c.post(
        "/api/cases/unclear/refund-conversation",
        json={
            "text": "환불을 어떻게 해야 할지 모르겠어요.",
            "message_date": "2026-12-18",
            "context": {
                "amount_scope": "unknown",
                "payment_status": "unknown",
                "request_status": "unknown",
            },
        },
    )
    assert result.status_code == 202
    p = result.json()["refund"]["refund"]
    assert p["amount"] is None and p["due_on"] is None
    assert p["status"] == "pending_review"


def test_evidence_api_withdraws_only_selected_file(repo):
    c = client()
    rid = active(c)
    base = f"/api/refunds/{rid}/receipts/r1"
    assert (
        c.post(
            f"/api/refunds/{rid}/receipts",
            json={
                "receipt_id": "r1",
                "amount": 1_920_000,
                "on": "2026-12-26",
                "evidence_ref": "bank",
                "evidence_hash": "bank-hash",
            },
        ).status_code
        == 200
    )
    attached = c.post(
        base + "/evidence",
        json={
            "evidence_id": "sms",
            "evidence_ref": "sms",
            "evidence_hash": "sms-hash",
            "expected_receipt_version": 1,
        },
    )
    assert attached.status_code == 200, attached.text
    other = client()
    body = {"expected_receipt_version": 2, "reason": "잘못 올린 문자"}
    assert other.post(base + "/evidence/sms/withdraw", json=body).status_code == 404
    removed = c.post(
        base + "/evidence/sms/withdraw", json=body, headers={"Idempotency-Key": "only-sms"}
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["confirmed_received"] == 1_920_000
    assert removed.json()["refund"]["status"] == "completed"
    assert (
        c.post(
            base + "/evidence/sms/withdraw", json=body, headers={"Idempotency-Key": "only-sms"}
        ).json()
        == removed.json()
    )


def owner(c: TestClient) -> str:
    return owner_for(c.cookies[COOKIE])


def reply(
    reply_id="rp-1",
    text=TEXT,
    due_quote="다음 주 금요일까지",
    amount_quote="192만 원",
    amount=1_920_000,
    corrects=None,
    request_confirmed=True,
    unused_value=1_920_000,
):
    return {
        "reply_text": text,
        "candidate": {
            "reply_id": reply_id,
            "message_date": "2026-12-18",
            "due_quote": due_quote,
            "amount_quote": amount_quote,
            "amount": amount,
            "corrects_reply_id": corrects,
        },
        "pass_id": "pass_a",
        "counterparty_ref": "biz_a_pilates",
        "request_confirmed": request_confirmed,
        "unused_value": unused_value,
    }


def submit(c, body=None, case_id="case-s01", **headers):
    return c.post(f"/api/cases/{case_id}/refund-replies", json=body or reply(), headers=headers)


def active(c, **confirm_extra) -> str:
    r = submit(c)
    assert r.status_code == 202, r.text
    rid = r.json()["refund"]["refund"]["refund_id"]
    ok = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1, **confirm_extra})
    assert ok.status_code == 200 and ok.json()["refund"]["status"] == "active", ok.text
    return rid


def check(c, day: str, replay_id=None):
    body = {"as_of": f"{day}T09:00:00+09:00"}
    if replay_id:
        body["replay_id"] = replay_id
    r = c.post("/api/refunds/check", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def receipt(c, rid, rcp_id, amount, evidence: str | None = "h1"):
    body = {"receipt_id": rcp_id, "amount": amount, "on": "2026-12-26"}
    if evidence:
        body |= {"evidence_ref": f"{evidence}.png", "evidence_hash": evidence}
    return c.post(f"/api/refunds/{rid}/receipts", json=body)


def verdict(r):
    j = r.json()
    return j["decision"], j["reasons"][0]


# ── 답변 접수 → 후보 ─────────────────────────────────────────
def test_reply_creates_candidate_202_with_server_parsed_terms():
    c = client()
    r = submit(c)
    assert r.status_code == 202
    assert verdict(r) == ("ACTION", "promise_candidate")
    p = r.json()["refund"]["refund"]
    assert p["status"] == "pending_review" and p["owner_id"] == owner(c)
    assert p["due_on"] == "2026-12-25" and p["due_basis"] == "relative_resolved"
    assert p["amount"] == 1_920_000 and p["terms_version"] == 1


def test_candidate_does_not_tick_before_user_confirms():
    c = client()
    submit(c)
    assert check(c, "2026-12-26")["events"] == []


def test_s17g_request_unconfirmed():
    c = client()
    r = submit(c, reply(request_confirmed=False))
    assert verdict(r) == ("HOLD", "request_unconfirmed")
    assert r.json()["case"]["checklist"]
    rid = r.json()["refund"]["refund"]["refund_id"]
    no = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert no.status_code == 409 and no.json()["error"] == "request_unconfirmed"
    ok = c.post(
        f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1, "request_confirmed": True}
    )
    assert ok.json()["refund"]["status"] == "active"


def test_s17c_ambiguous_due_hold():
    c = client()
    text = "환불금 192만 원은 곧 처리해 드릴게요."
    r = submit(c, reply(text=text, due_quote="곧 처리해 드릴게요"))
    assert verdict(r) == ("HOLD", "due_unresolved")
    rid = r.json()["refund"]["refund"]["refund_id"]
    assert r.json()["refund"]["refund"]["due_on"] is None
    no = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert no.status_code == 409 and no.json()["error"] == "due_required"
    ok = c.post(
        f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1, "due_on": "2026-12-31"}
    )
    assert ok.json()["refund"]["due_on"] == "2026-12-31"
    assert ok.json()["refund"]["due_basis"] == "explicit_date"


def test_s17h_amount_over_unused():
    text = "환불금 300만 원은 12월 25일까지 입금 예정입니다."
    r = submit(
        client(),
        reply(text=text, due_quote="12월 25일까지", amount_quote="300만 원", amount=3_000_000),
    )
    assert verdict(r) == ("HOLD", "amount_conflict")


def test_model_amount_mismatch_is_hold_and_server_value_wins():
    r = submit(client(), reply(amount=1_290_000))  # 모델이 잘못 읽음
    assert verdict(r) == ("HOLD", "amount_conflict")
    assert r.json()["refund"]["refund"]["amount"] == 1_920_000


def test_model_amount_without_quote_is_ignored():
    r = submit(client(), reply(amount_quote=None, amount=1_920_000))
    assert r.json()["refund"]["refund"]["amount"] is None


def test_quote_not_in_reply_is_422():
    r = submit(client(), reply(due_quote="12월 24일까지"))
    assert r.status_code == 422 and r.json()["error"] == "quote_not_in_reply"


def test_second_reply_for_same_case_needs_correction_link():
    c = client()
    submit(c)
    r = submit(c, reply(reply_id="rp-2"))
    assert r.status_code == 409 and r.json()["error"] == "promise_exists"


def test_correction_target_must_exist():
    r = submit(client(), reply(reply_id="rp-2", corrects="nope"))
    assert r.status_code == 409 and r.json()["error"] == "correction_target_not_found"


# ── D+1 tick ─────────────────────────────────────────────────
def test_s17a_tick_on_day_after_due():
    c = client()
    rid = active(c)
    assert check(c, "2026-12-25")["events"] == []
    out = check(c, "2026-12-26")
    assert len(out["events"]) == 1
    ev = out["events"][0]
    assert ev["ref"] == {"kind": "refund", "ref_id": rid, "owner_id": owner(c)}
    assert ev["kind"] == "deadline" and ev["source_kind"] == "internal"
    o = out["outcomes"][0]
    assert (o["decision"], o["reasons"][0]) == ("ACTION", "receipt_check_due")


def test_s17f2_already_asked_this_cycle():
    c = client()
    active(c)
    check(c, "2026-12-26")
    assert check(c, "2026-12-27")["events"] == []  # 같은 기한 · 같은 버전 → 실제 점검은 한 번
    out = check(c, "2026-12-27", replay_id="S17-F2")  # 재생은 키가 따로라 tick은 나오지만
    assert out["events"][0]["source_kind"] == "replay"
    o = out["outcomes"][0]
    assert (o["decision"], o["reasons"][0]) == ("SILENT", "already_asked_this_cycle")


def test_s17p_reminder_off():
    c = client()
    active(c, reminder_enabled=False)
    o = check(c, "2026-12-26")["outcomes"][0]
    assert (o["decision"], o["reasons"][0]) == ("SILENT", "reminder_off")


def test_replay_same_id_is_idempotent_and_does_not_block_live():
    c = client()
    active(c)
    assert len(check(c, "2026-12-26", replay_id="demo")["events"]) == 1
    assert check(c, "2026-12-26", replay_id="demo")["events"] == []
    assert len(check(c, "2026-12-26")["events"]) == 1


# ── 수령 ─────────────────────────────────────────────────────
def test_s17d_partial_then_s17i_full():
    c = client()
    rid = active(c)
    r = receipt(c, rid, "r1", 900_000, "h1")
    assert verdict(r) == ("ACTION", "partial_receipt")
    v = r.json()["refund"]
    assert v["refund"]["status"] == "active" and v["remaining"] == 1_020_000
    r = receipt(c, rid, "r2", 1_020_000, "h2")
    assert verdict(r) == ("ACTION", "fully_received")
    assert r.json()["refund"]["refund"]["status"] == "completed"
    assert r.json()["refund"]["remaining"] == 0


def test_s17b_after_completion_silent():
    c = client()
    rid = active(c)
    receipt(c, rid, "r1", 1_920_000, "h1")
    assert check(c, "2026-12-26")["events"] == []  # 완료된 약속은 tick을 만들지 않는다
    r = c.post(
        f"/api/refunds/{rid}/answer", json={"answer": "not_received", "expected_terms_version": 1}
    )
    assert verdict(r) == ("SILENT", "already_completed")
    assert verdict(receipt(c, rid, "r9", 10_000, "h9")) == ("SILENT", "already_completed")


def test_s17f_same_evidence_silent():
    c = client()
    rid = active(c)
    receipt(c, rid, "r1", 900_000, "same")
    r = receipt(c, rid, "r2", 900_000, "same")
    assert verdict(r) == ("SILENT", "duplicate_event")
    assert r.json()["refund"]["confirmed_received"] == 900_000


def test_unverified_receipt_not_counted_until_evidence():
    c = client()
    rid = active(c)
    r = receipt(c, rid, "r1", 1_920_000, evidence=None)
    assert verdict(r) == ("HOLD", "receipt_unverified")
    assert r.json()["refund"]["confirmed_received"] == 0
    r = receipt(c, rid, "r1", 1_920_000, "h1")  # 같은 수령에 증빙 → 확인
    assert verdict(r) == ("ACTION", "fully_received")


def test_pending_receipt_blocks_completion():
    c = client()
    rid = active(c)
    receipt(c, rid, "r0", 10_000, evidence=None)
    r = receipt(c, rid, "r1", 1_920_000, "h1")
    assert verdict(r) == ("HOLD", "receipt_unverified")
    assert r.json()["refund"]["refund"]["status"] == "active"


def test_receipt_conflict_same_id_different_amount():
    c = client()
    rid = active(c)
    receipt(c, rid, "r1", 900_000, "h1")
    r = receipt(c, rid, "r1", 800_000, "h1")
    assert r.status_code == 409 and r.json()["error"] == "receipt_conflict"


def test_receipt_requires_active():
    c = client()
    rid = submit(c).json()["refund"]["refund"]["refund_id"]
    r = receipt(c, rid, "r1", 900_000)
    assert r.status_code == 409 and r.json()["error"] == "not_active"


# ── 정정 ─────────────────────────────────────────────────────
def correction(due_quote="1월 8일로 변경되었습니다", text=None):
    text = text or f"안내드린 환불 일정이 {due_quote}."
    return reply(
        reply_id="rp-2",
        text=text,
        due_quote=due_quote,
        amount_quote=None,
        amount=None,
        corrects="rp-1",
    )


def test_s17e_correction_kills_old_tick():
    c = client()
    rid = active(c)
    c.post(
        f"/api/refunds/{rid}/answer", json={"answer": "not_received", "expected_terms_version": 1}
    )
    r = submit(c, correction())
    assert verdict(r) == ("ACTION", "correction_received")
    v = r.json()["refund"]
    assert v["pending_terms"]["due_on"] == "2027-01-08"
    assert v["refund"]["terms_version"] == 1  # 사용자 확인 전에는 그대로
    assert [d["status"] for d in v["followups"]] == ["invalidated"]

    ok = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    p = ok.json()["refund"]
    assert (p["terms_version"], p["due_on"], ok.json()["pending_terms"]) == (2, "2027-01-08", None)
    assert p["amount"] == 1_920_000  # 정정에 금액 언급 없음 → 유지

    assert check(c, "2026-12-26")["events"] == []  # 옛 기한(12/25)의 D+1 → 0건
    out = check(c, "2027-01-09")
    assert len(out["events"]) == 1 and out["outcomes"][0]["decision"] == "ACTION"

    stale = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert stale.status_code == 409 and stale.json()["error"] == "stale_terms"
    assert stale.json()["terms_version"] == 2


def test_correction_after_old_tick_fired_then_new_cycle_asks_again():
    c = client()
    rid = active(c)
    assert len(check(c, "2026-12-26")["events"]) == 1
    submit(c, correction())
    c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert check(c, "2026-12-27")["events"] == []
    o = check(c, "2027-01-09")["outcomes"][0]
    assert (o["decision"], o["reasons"][0]) == ("ACTION", "receipt_check_due")


def test_correction_with_ambiguous_date_holds_and_keeps_terms():
    c = client()
    rid = active(c)
    r = submit(c, correction(due_quote="곧 다시 안내드리겠습니다"))
    assert verdict(r) == ("HOLD", "due_unresolved")
    assert r.json()["refund"]["pending_terms"] is None
    assert c.get(f"/api/refunds/{rid}").json()["refund"]["due_on"] == "2026-12-25"


def test_correction_on_candidate_applies_immediately_with_version_bump():
    c = client()
    rid = submit(c).json()["refund"]["refund"]["refund_id"]
    r = submit(c, correction())
    p = r.json()["refund"]["refund"]
    assert (p["status"], p["terms_version"], p["due_on"]) == ("pending_review", 2, "2027-01-08")
    stale = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1})
    assert stale.status_code == 409 and stale.json()["error"] == "stale_terms"


# ── 받았어요 / 아직이에요 / 기한 바뀜 ───────────────────────────
def answer(c, rid, choice, version=1, **extra):
    return c.post(
        f"/api/refunds/{rid}/answer",
        json={"answer": choice, "expected_terms_version": version, **extra},
    )


def test_not_received_makes_one_followup_draft():
    c = client()
    rid = active(c)
    r = answer(c, rid, "not_received")
    assert verdict(r) == ("ACTION", "not_received_followup")
    draft_id = r.json()["case"]["artifact_ids"][0]
    d = r.json()["refund"]["followups"][0]
    assert d["draft_id"] == draft_id and d["status"] == "pending_approval"
    assert "1,920,000원" in d["body"] and "2026-12-25" in d["body"]
    again = answer(c, rid, "not_received")
    assert verdict(again) == ("SILENT", "duplicate_event")
    assert len(again.json()["refund"]["followups"]) == 1


def test_due_changed_bumps_terms_and_invalidates_draft():
    c = client()
    rid = active(c)
    answer(c, rid, "not_received")
    r = answer(c, rid, "due_changed", new_due_on="2027-01-08")
    assert verdict(r) == ("ACTION", "correction_received")
    v = r.json()["refund"]
    assert v["refund"]["terms_version"] == 2
    assert [d["status"] for d in v["followups"]] == ["invalidated"]
    assert check(c, "2026-12-26")["events"] == []
    stale = answer(c, rid, "not_received", version=1)
    assert stale.status_code == 409 and stale.json()["error"] == "stale_terms"


def test_due_changed_without_date_holds():
    c = client()
    rid = active(c)
    assert verdict(answer(c, rid, "due_changed")) == ("HOLD", "due_unresolved")


def test_received_without_evidence_holds_with_evidence_counts():
    c = client()
    rid = active(c)
    assert verdict(answer(c, rid, "received")) == ("HOLD", "receipt_unverified")
    rcp = {
        "receipt_id": "r1",
        "amount": 900_000,
        "on": "2026-12-26",
        "evidence_ref": "t.png",
        "evidence_hash": "h1",
    }
    assert verdict(answer(c, rid, "received", receipt=rcp)) == ("ACTION", "partial_receipt")


# ── 사용자 격리 ──────────────────────────────────────────────
def test_cross_user_access_is_404_everywhere():
    a, b = client(), client()
    rid = active(a)
    assert b.get(f"/api/refunds/{rid}").status_code == 404
    assert b.get("/api/refunds").json() == []
    assert (
        b.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1}).status_code == 404
    )
    assert receipt(b, rid, "r1", 900_000).status_code == 404
    assert answer(b, rid, "not_received").status_code == 404
    assert check(b, "2026-12-26")["events"] == []  # B의 점검은 A의 약속을 건드리지 않는다
    assert len(check(a, "2026-12-26")["events"]) == 1
    # B가 A의 답변 ID로 정정을 보내도 A의 약속에 닿지 않는다
    r = submit(b, correction())
    assert r.status_code == 409 and r.json()["error"] == "correction_target_not_found"


def test_same_ids_in_two_users_do_not_collide():
    a, b = client(), client()
    ra, rb = active(a), active(b)
    assert ra != rb
    receipt(a, ra, "r1", 1_920_000, "same-hash")
    r = receipt(b, rb, "r1", 900_000, "same-hash")  # 다른 사용자라 중복 아님
    assert verdict(r) == ("ACTION", "partial_receipt")


def test_no_session_is_401():
    assert TestClient(app).get("/api/refunds").status_code == 401


def test_owner_id_in_body_is_rejected():
    body = reply() | {"owner_id": "user_b"}
    assert submit(client(), body).status_code == 422


# ── 재전송 · 멱등 ────────────────────────────────────────────
def test_same_reply_resent_is_silent_and_single_promise():
    c = client()
    first = submit(c)
    again = submit(c)
    assert again.status_code == 202 and verdict(again) == ("SILENT", "duplicate_event")
    assert (
        again.json()["refund"]["refund"]["refund_id"]
        == first.json()["refund"]["refund"]["refund_id"]
    )
    assert len(c.get("/api/refunds").json()) == 1


def test_same_reply_id_different_content_is_409():
    c = client()
    submit(c)
    r = submit(c, reply(text=TEXT + " 감사합니다."))
    assert r.status_code == 409 and r.json()["error"] == "reply_conflict"


def test_idempotency_key_returns_first_response_without_new_case():
    c = client()
    rid = active(c)
    h = {"Idempotency-Key": "k-1"}
    body = {
        "receipt_id": "r1",
        "amount": 900_000,
        "on": "2026-12-26",
        "evidence_ref": "t.png",
        "evidence_hash": "h1",
    }
    r1 = c.post(f"/api/refunds/{rid}/receipts", json=body, headers=h)
    r2 = c.post(f"/api/refunds/{rid}/receipts", json=body, headers=h)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert len(c.get(f"/api/refunds/{rid}").json()["cases"]) == 2  # 답변 1 + 수령 1
    other = c.post(f"/api/refunds/{rid}/receipts", json=body | {"amount": 1}, headers=h)
    assert other.status_code == 409 and other.json()["error"] == "idempotency_key_reused"


def test_idempotency_key_on_reply_keeps_202():
    c = client()
    r1 = submit(c, **{"Idempotency-Key": "k-r"})
    r2 = submit(c, **{"Idempotency-Key": "k-r"})
    assert r2.status_code == 202 and r1.json() == r2.json()


def test_idempotency_keys_are_per_user():
    a, b = client(), client()
    ra = submit(a, **{"Idempotency-Key": "same"})
    rb = submit(b, **{"Idempotency-Key": "same"})
    assert ra.json()["refund"]["refund"]["refund_id"] != rb.json()["refund"]["refund"]["refund_id"]
    assert rb.json()["refund"]["refund"]["owner_id"] == owner(b)


def test_get_detail_has_cases_in_order():
    c = client()
    rid = active(c)
    check(c, "2026-12-26")
    cases = c.get(f"/api/refunds/{rid}").json()["cases"]
    assert [x["reasons"][0] for x in cases] == ["promise_candidate", "receipt_check_due"]


# ── 세션 저장소 연결 (쿠키 값을 owner로 믿지 않는다) ─────────────
def test_forged_cookie_is_401():
    victim = client()
    rid = active(victim)
    for forged in ("user_a", owner(victim)):  # 지어낸 값, 남의 owner_id를 쿠키에 넣어도
        c = TestClient(app, cookies={COOKIE: forged})
        assert c.get("/api/refunds").status_code == 401
        assert c.get(f"/api/refunds/{rid}").status_code == 401


def test_session_id_never_appears_in_responses():
    c = client()
    rid = active(c)
    sid = c.cookies[COOKIE]
    out = c.post("/api/refunds/check", json={"as_of": "2026-12-26T09:00:00+09:00"}).text
    assert sid not in out and sid not in c.get(f"/api/refunds/{rid}").text
    assert owner(c) != sid


def test_ending_session_deletes_refund_data(repo):
    c = client()
    rid = active(c)
    who = owner(c)
    sid = c.cookies[COOKIE]
    assert c.delete("/api/session").status_code == 204
    assert repo.read(who).promises == {}
    assert TestClient(app, cookies={COOKIE: sid}).get(f"/api/refunds/{rid}").status_code == 401


def test_expired_session_is_401_and_data_is_dropped(repo):
    t = [0.0]
    app.state.sessions = reg = SessionRegistry(FIX, ttl_s=100, max_sessions=10, clock=lambda: t[0])
    reg.add_drop_listener(repo.drop)
    c = client()
    rid = active(c)
    who = owner(c)
    t[0] = 101
    assert c.get(f"/api/refunds/{rid}").status_code == 401
    assert repo.read(who).promises == {}


def test_restarting_session_starts_empty():
    c = client()
    active(c)
    c.delete("/api/session")
    assert c.post("/api/session").status_code == 201
    assert c.get("/api/refunds").json() == []


# ── 화면용 서버 사실 (프론트 계약) ───────────────────────────────
def test_view_has_reply_text_quotes_and_request_time():
    c = client()
    v = submit(c).json()["refund"]
    assert v["replies"] == [
        {
            "reply_id": "rp-1",
            "message_date": "2026-12-18",
            "reply_text": TEXT,
            "due_quote": "다음 주 금요일까지",
            "amount_quote": "192만 원",
            "corrects_reply_id": None,
            "received_at": NOW.isoformat(),
            "conversation_context": None,
        }
    ]
    assert v["unused_value"] == 1_920_000
    assert v["request_confirmed_at"] == NOW.isoformat()
    assert v["latest_case"]["reasons"] == ["promise_candidate"]
    assert v["terms_history"] == [] and v["reminder_enabled"] is None


def test_latest_case_skips_duplicate_resend():
    c = client()
    submit(c)
    v = submit(c).json()["refund"]
    assert v["latest_case"]["reasons"] == ["promise_candidate"]


def test_terms_history_after_correction():
    c = client()
    rid = active(c)
    submit(c, correction())
    v = c.post(f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1}).json()
    assert [r["reply_id"] for r in v["replies"]] == ["rp-1", "rp-2"]
    assert v["terms_history"] == [
        {
            "terms_version": 1,
            "due_on": "2026-12-25",
            "due_basis": "relative_resolved",
            "amount": 1_920_000,
            "reply_id": "rp-1",
            "replaced_at": NOW.isoformat(),
        }
    ]


def test_user_due_change_history_has_no_reply():
    c = client()
    rid = active(c)
    v = answer(c, rid, "due_changed", new_due_on="2027-01-08").json()["refund"]
    assert v["terms_history"][0]["reply_id"] == "rp-1"  # 바뀌기 전 조건의 근거
    assert v["refund"]["due_basis"] == "explicit_date"


def test_last_asked_and_reminder_flags():
    c = client()
    rid = active(c, reminder_enabled=True)
    out = check(c, "2026-12-26")
    v = out["outcomes"][0]["refund"]
    assert v["last_asked_at"] == "2026-12-26T09:00:00+09:00" and v["reminder_enabled"] is True
    assert v["latest_case"]["reasons"] == ["receipt_check_due"]
    assert c.get(f"/api/refunds/{rid}").json()["last_asked_at"] == "2026-12-26T09:00:00+09:00"


def test_confirm_with_same_due_keeps_basis():
    c = client()
    rid = submit(c).json()["refund"]["refund"]["refund_id"]
    v = c.post(
        f"/api/refunds/{rid}/confirm", json={"expected_terms_version": 1, "due_on": "2026-12-25"}
    ).json()
    assert v["refund"]["due_basis"] == "relative_resolved"
