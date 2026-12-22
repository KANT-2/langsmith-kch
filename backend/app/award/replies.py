"""P0-05 실제 답변 기반 후속 관리 (#101 호환 어댑터).

스레드 연결·답변 추출/분류·신뢰 구분·중복 방지·확인 반영·후속 요청서 준비의 판단과 저장은
v15.replies(단일 규칙: gmail_thread_link·counterparty_reply·reply_settlement 문서)가 맡는다.
이 모듈은 #101 화면 계약(link_id·reply_id·baseline/comparison·suggested_h9_response 등)으로
변환만 한다. 새 판단·중복 저장을 만들지 않는다.

- 추가 요청서는 v15.prepare_followup → 기존 `prepare_re_request`로 '승인 대기 초안'만 준비한다.
- 중복 message_id·잘못된 스레드·정정으로 대체된 사건·재인증 필요 상태를 막는다.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.v15 import replies as v15rp

# v15와 같은 저장소를 읽고 쓴다
LINK = v15rp.THREAD  # gmail_thread_link (doc_id = thread_id)
REPLY = v15rp.REPLY  # counterparty_reply (doc_id = message_id)
MAX_BODY = 20_000

_C15_TO_AWARD = {
    "full_accept": "accepted",
    "partial_accept": "partial_accept",
    "rejection": "rejected",
    "deadline_change": "deadline_changed",
    "unclear": "needs_review",
    "no_reply": "no_reply",
}

_SUGGESTED_ACTION = {
    "accepted": "답변 내용을 확인하고, 실제 입금을 확인했다면"
    " 환불 확인 응답에 '다 받았어요'로 기록해 주세요.",
    "partial_accept": "받은 금액을 확인한 뒤 환불 확인 응답에"
    " '일부만 받았어요'와 금액을 기록해 주세요.",
    "rejected": "거절 사유를 확인하고 추가 요청서 준비·카드사 할부 항변·"
    "1372 상담 경로를 검토해 보세요.",
    "deadline_changed": "새로 제시된 기한을 환불 예정일로 다시 등록해 계속 추적할 수 있어요.",
    "needs_review": "금액·기한이 분명하지 않아요. 원문을 직접 확인하고"
    " 환불 확인 응답으로 기록해 주세요.",
}


class ReplyError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


def _to_award_error(e: v15rp.ReplyError) -> ReplyError:
    return ReplyError(e.status, e.code, e.detail, **(e.extra or {}))


def _mask(text: str) -> str:
    from app.p0b import ocr_guard

    masked, _rows = ocr_guard.mask_pii(text)
    return masked


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        dt = datetime.fromisoformat(value)
    else:
        return kst_now()
    return dt if dt.tzinfo else dt.replace(tzinfo=KST)


def _link_id(thread_id: str) -> str:
    return "glink-" + hashlib.sha256(thread_id.encode("utf-8")).hexdigest()[:12]


def _reply_id(message_id: str) -> str:
    return "grep-" + hashlib.sha256(message_id.encode("utf-8")).hexdigest()[:12]


def _reply_view(doc: dict[str, Any]) -> dict[str, Any]:
    """v15 답변 문서 → #101 응답 모양 (판단은 v15 문서 값을 그대로 쓴다)."""
    ex = doc.get("extracted") or {}
    cls = _C15_TO_AWARD.get(doc.get("classification") or "unclear", "needs_review")
    req = doc.get("request") or {}
    amounts_det = ex.get("amount_details") or [
        {"value": v, "raw": f"{int(v):,}원"} for v in ex.get("amounts") or []
    ]
    dates_det = ex.get("date_details") or [{"date": d, "raw": d} for d in ex.get("dates") or []]
    cond_det = ex.get("condition_details") or [
        {"kind": c, "text": c} for c in ex.get("conditions") or []
    ]
    baseline_amount = req.get("amount")
    expected_on = req.get("expected_on")
    amount_difference = (
        amounts_det[0]["value"] - baseline_amount
        if amounts_det and baseline_amount is not None
        else None
    )
    date_changed = bool(dates_det) and expected_on != dates_det[0]["date"]
    signals: list[str] = []
    if cls == "rejected":
        signals.append("rejected")
    else:
        if amounts_det:
            signals.append("amount")
        if date_changed:
            signals.append("date_changed")
        if cls == "accepted" and not amounts_det:
            signals.append("accepted_without_amount")
        if cond_det:
            signals.append("conditions")
    if req.get("source") == "refund_check":
        remaining_source = "환불 확인 기록(남은 금액)"
    elif baseline_amount is not None:
        remaining_source = "이용권 남은 값 단순 환산"
    else:
        remaining_source = None
    baseline = {
        "case_id": doc.get("case_id"),
        "pass_id": doc.get("pass_id"),
        "remaining_amount": baseline_amount,
        "remaining_source": remaining_source,
        "expected_refund_on": expected_on,
        "refund_status": None,
    }
    if cls == "partial_accept":
        amount_match = "partial"
    elif cls == "accepted":
        amount_match = "full"
    else:
        amount_match = None
    thread_id = doc.get("thread_id")
    return {
        "reply_id": _reply_id(str(doc.get("message_id") or "")),
        "message_id": doc.get("message_id"),
        "thread_id": thread_id,
        "link_id": _link_id(thread_id) if thread_id else None,
        "case_id": doc.get("case_id"),
        "goal_id": doc.get("goal_id"),
        "pass_id": doc.get("pass_id"),
        "sender": _mask(str(doc.get("sender") or ""))[:200] or None,
        "subject": _mask(str(doc.get("subject") or ""))[:200] or None,
        "body_excerpt": _mask(str(doc.get("text_excerpt") or ""))[:1200],
        "received_at": doc.get("received_at"),
        "recorded_at": doc.get("recorded_at") or doc.get("received_at"),
        "baseline": baseline,
        "extracted": {"amounts": amounts_det, "dates": dates_det, "conditions": cond_det},
        "comparison": {
            "baseline_amount": baseline_amount,
            "baseline_amount_source": remaining_source,
            "baseline_expected_refund_on": expected_on,
            "amount_difference": amount_difference,
            "date_changed": date_changed,
            "amount_match": amount_match,
        },
        "classification": cls,
        "signals": signals,
        "rejected": cls == "rejected",
        "accepts": cls in ("accepted", "partial_accept"),
        "suggested_h9_response": {"accepted": "received", "partial_accept": "partial"}.get(cls),
        "suggested_action": _SUGGESTED_ACTION.get(cls, _SUGGESTED_ACTION["needs_review"]),
        "applied_to_refund_check": bool(doc.get("applied")),
        "auto_sent": False,
        "prepared_draft_id": doc.get("prepared_draft_id"),
        # v15 답변의 출처 신뢰·확인 상태 (화면의 경고 배지·확인 버튼용 · 기존 필드 변경 없음)
        "source_trust": doc.get("source_trust"),
        "trusted": bool(doc.get("trusted")),
        "status": doc.get("status"),
        "warnings": list(doc.get("warnings") or []),
        "applied": bool(doc.get("applied")),
        "applied_detail": doc.get("applied_detail"),
        "confirmed_at": doc.get("confirmed_at"),
    }


def _raw_replies(
    store, *, link_id: str | None = None, thread_id: str | None = None
) -> list[dict[str, Any]]:
    rows = [doc for _id, _v, doc in store.list_docs(REPLY)]
    if link_id:
        rows = [r for r in rows if _link_id(str(r.get("thread_id") or "")) == link_id]
    if thread_id:
        rows = [r for r in rows if r.get("thread_id") == thread_id]
    return sorted(rows, key=lambda r: r.get("received_at") or "", reverse=True)


def _replies(
    store, *, link_id: str | None = None, thread_id: str | None = None
) -> list[dict[str, Any]]:
    return [_reply_view(r) for r in _raw_replies(store, link_id=link_id, thread_id=thread_id)]


def _link_view(store, doc: dict[str, Any]) -> dict[str, Any]:
    thread_id = str(doc.get("thread_id") or "")
    raw = _raw_replies(store, thread_id=thread_id)
    mapped = [_reply_view(r) for r in raw]
    last = mapped[0] if mapped else None
    return {
        "link_id": _link_id(thread_id),
        "thread_id": thread_id,
        "pass_id": doc.get("pass_id"),
        "case_id": doc.get("case_id"),
        "goal_id": doc.get("goal_id"),
        "draft_id": doc.get("draft_id"),
        "status": "active",
        "message_ids": [r.get("message_id") for r in reversed(raw)][-50:],
        "created_at": doc.get("linked_at"),
        "updated_at": doc.get("updated_at") or doc.get("linked_at"),
        "last_reply_at": last["received_at"] if last else None,
        "last_status": last["classification"] if last else "no_reply",
        "reply_count": len(mapped),
        "reply_status": last["classification"] if last else "no_reply",
        "last_reply": None
        if not last
        else {
            "reply_id": last["reply_id"],
            "message_id": last["message_id"],
            "classification": last["classification"],
            "received_at": last["received_at"],
            "summary": _summary_line(last),
        },
    }


def _summary_line(reply: dict[str, Any]) -> str:
    c = reply["classification"]
    amt = (reply.get("extracted") or {}).get("amounts") or []
    dates = (reply.get("extracted") or {}).get("dates") or []
    if c == "partial_accept" and amt:
        return f"일부 수락 — 답변 금액 {amt[0]['value']:,}원"
    if c == "accepted":
        return f"수락 — 합의 금액 {amt[0]['value']:,}원" if amt else "수락 답변"
    if c == "rejected":
        return "거절 답변"
    if c == "deadline_changed" and dates:
        return f"기한 변경 — {dates[0]['date']}"
    return "추가 확인 필요"


def create_link(store, body: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Gmail 스레드를 사건·목표에 연결한다 (v15 link_thread 단일 저장)."""
    from app.tasks import lifecycle as lc

    thread_id = str(body.get("thread_id") or "").strip()
    if not thread_id or len(thread_id) > 240:
        raise ReplyError(422, "invalid_thread", "thread_id(스레드 ID)가 필요해요")
    case_id = body.get("case_id") or None
    goal_id = body.get("goal_id") or None
    pass_id = body.get("pass_id") or None

    if goal_id:
        hit = lc.get_goal(store, str(goal_id))
        if hit is None:
            raise ReplyError(404, "goal_not_found", "맡긴 일을 찾지 못했어요")
        goal = hit[1]
        if not case_id:
            case_id = goal["case_ids"][-1]
        pass_id = pass_id or goal.get("pass_id")
    if case_id:
        case = store.get_case(str(case_id))
        if case is None:
            raise ReplyError(404, "case_not_found", "사건을 찾지 못했어요")
        pass_id = pass_id or case.pass_id
    if not case_id and not pass_id:
        raise ReplyError(422, "link_target_required", "case_id·goal_id·pass_id 중 하나는 필요해요")
    if pass_id and store.get_pass(str(pass_id)) is None:
        raise ReplyError(404, "pass_not_found", "이용권을 찾지 못했어요")

    existing = v15rp.get_thread_link(store, thread_id)
    if existing is not None:
        same = (
            existing.get("case_id") == case_id
            and existing.get("goal_id") == goal_id
            and existing.get("pass_id") == pass_id
        )
        if same:
            return _link_view(store, existing), False
        raise ReplyError(
            409,
            "thread_already_linked",
            "이 스레드는 다른 사건·목표에 이미 연결돼 있어요",
            existing_link_id=_link_id(thread_id),
        )

    try:
        doc = v15rp.link_thread(
            store,
            thread_id=thread_id,
            case_id=str(case_id) if case_id else None,
            pass_id=str(pass_id) if pass_id else None,
            goal_id=str(goal_id) if goal_id else None,
        )
    except v15rp.ReplyError as e:
        raise _to_award_error(e) from e
    return _link_view(store, doc), True


def list_links(store) -> list[dict[str, Any]]:
    """연결 목록 + 답변 상태 요약. 답변이 없으면 no_reply."""
    docs = [body for _id, _v, body in store.list_docs(LINK)]
    docs.sort(key=lambda r: r.get("linked_at") or "", reverse=True)
    return [_link_view(store, doc) for doc in docs]


def thread_status(store, thread_id: str) -> dict[str, Any]:
    """스레드 하나의 답변 상태. 답변이 없으면 status=no_reply."""
    doc = v15rp.get_thread_link(store, thread_id)
    if doc is None:
        raise ReplyError(404, "thread_not_linked", "이 Gmail 스레드는 연결돼 있지 않아요")
    rows = _replies(store, thread_id=thread_id)
    return {
        "thread_id": thread_id,
        "link_id": _link_id(thread_id),
        "status": rows[0]["classification"] if rows else "no_reply",
        "reply_count": len(rows),
        "replies": rows,
    }


def _check_connector(store) -> None:
    """Google 연결이 만료돼 재인증이 필요하면 답변을 더 받지 않는다 (권한 만료 방어)."""
    from app.connectors import tokens

    st = tokens.token_status(store, "google")
    if st.get("connected") and st.get("needs_reauth"):
        raise ReplyError(
            409,
            "reauth_required",
            "Google 연결이 만료됐어요. 다시 연결한 뒤 답변을 불러와 주세요",
        )


def record_reply(store, body: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """답변 하나를 v15.replies.assess_reply로 분석·저장한다. 같은 message_id는 한 번만."""
    message_id = str(body.get("message_id") or "").strip()
    thread_id = str(body.get("thread_id") or "").strip()
    text = str(body.get("body") or "").strip()
    if not message_id or len(message_id) > 300:
        raise ReplyError(422, "invalid_message_id", "message_id가 필요해요")
    if not thread_id:
        raise ReplyError(422, "invalid_thread", "thread_id가 필요해요")
    if not text:
        raise ReplyError(422, "empty_body", "답변 본문이 비어 있어요")
    if len(text) > MAX_BODY:
        raise ReplyError(413, "body_too_large", "답변 본문이 너무 길어요")

    existing = store.get_doc(REPLY, message_id)
    if existing is not None:
        return _reply_view(existing[1]), False
    source_trust = body.get("source_trust")
    if source_trust not in (None, "user_confirmed"):
        raise ReplyError(
            422, "invalid_source_trust", "source_trust는 user_confirmed만 보낼 수 있어요"
        )
    _check_connector(store)

    link = v15rp.get_thread_link(store, thread_id)
    if link is None:
        raise ReplyError(
            404, "thread_not_linked", "이 Gmail 스레드는 사건·목표에 연결돼 있지 않아요"
        )
    if link.get("case_id") and store.successor_case(link["case_id"]) is not None:
        succ = store.successor_case(link["case_id"])
        raise ReplyError(
            409,
            "link_stale",
            "이 스레드에 연결된 사건이 정정 공지로 대체됐어요. 새 사건에 다시 연결해 주세요",
            new_case_id=succ.case_id if succ else None,
        )

    moment = _parse_dt(body.get("received_at"))
    try:
        doc = v15rp.assess_reply(
            store,
            message_id=message_id,
            thread_id=thread_id,
            case_id=link.get("case_id"),
            sender=str(body.get("sender") or ""),
            subject=str(body.get("subject") or ""),
            authentication_results=body.get("authentication_results"),
            text=text,
            source_trust=source_trust,
            at=moment,
        )
    except v15rp.ReplyError as e:
        raise _to_award_error(e) from e
    return _reply_view(doc), True


def prepare_request(store, reply_id: str) -> dict[str, Any]:
    """답변 뒤 필요한 추가 요청서를 v15.prepare_followup으로 '초안'만 준비한다."""
    hit = None
    for _id, _v, doc in store.list_docs(REPLY):
        mid = str(doc.get("message_id") or "")
        if _reply_id(mid) == reply_id or mid == reply_id:
            hit = dict(doc)
            break
    if hit is None:
        raise ReplyError(404, "reply_not_found", "답변 기록을 찾지 못했어요")
    view = _reply_view(hit)
    if hit.get("prepared_draft_id"):
        existing = store.get_draft(hit["prepared_draft_id"])
        if existing is not None and existing.status.value == "pending_approval":
            raise ReplyError(
                409,
                "pending_draft",
                "이미 추가 요청서 초안이 준비돼 있어요",
                draft_id=existing.draft_id,
            )
    if view["classification"] == "accepted":
        raise ReplyError(409, "not_needed", "수락 답변이면 추가 요청서를 준비하지 않아요")
    if not hit.get("case_id"):
        raise ReplyError(409, "no_case", "이 답변은 사건과 연결돼 있지 않아요")
    try:
        out = v15rp.prepare_followup(store, str(hit["case_id"]))
    except v15rp.ReplyError as e:
        raise _to_award_error(e) from e
    draft = out["draft"]
    draft_id = draft["draft_id"]
    if not out.get("created"):
        raise ReplyError(
            409, "pending_draft", "이미 추가 요청서 초안이 준비돼 있어요", draft_id=draft_id
        )
    quote_line = _summary_line(view)
    with store.lock:
        cur = store.get_doc(REPLY, hit["message_id"])
        if cur is not None:
            body = dict(cur[1])
            body["prepared_draft_id"] = draft_id
            body["prepared_at"] = kst_now().isoformat()
            body["prepared_reason"] = quote_line
            store.put_doc(REPLY, hit["message_id"], body)
    return {
        "reply_id": view["reply_id"],
        "case_id": hit.get("case_id"),
        "draft_id": draft_id,
        "draft_status": "pending_approval",
        "auto_sent": False,
        "note": "초안만 준비했어요. 보내려면 사용자가 요청서를 확인하고 직접 승인해야 해요",
    }


__all__ = [
    "LINK",
    "MAX_BODY",
    "REPLY",
    "ReplyError",
    "create_link",
    "list_links",
    "prepare_request",
    "record_reply",
    "thread_status",
]
