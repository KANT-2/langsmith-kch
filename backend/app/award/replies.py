"""P0-05 실제 답변 기반 후속 관리.

- Gmail 스레드 ↔ 이용권·사건·목표 연결 계약(문서 `award_gmail_link`).
- 답변 메일에서 금액·기한·조건을 규칙으로 추출해 기존 요청·계약·환불 확인 기록과 비교한다.
- 분류: 답변 없음(no_reply) · 수락(accepted) · 부분 수락(partial_accept) · 거절(rejected) ·
  기한 변경(deadline_changed) · 추가 확인 필요(needs_review).
- 추가 요청서는 기존 `prepare_re_request`로 '승인 대기 초안'만 준비한다. 자동 발송·결제 없음.
- 중복 message_id·잘못된 스레드·정정으로 대체된 사건·재인증 필요 상태를 막는다.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from typing import Any

from app.approval.store import KST, new_id
from app.approval.store import now as kst_now

LINK = "award_gmail_link"
REPLY = "award_gmail_reply"
MAX_BODY = 20_000


class ReplyError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


_NUM_KO = re.compile(r"(\d+(?:\.\d+)?)\s*만\s*원?")
_NUM_CHEON = re.compile(r"(\d+)\s*천\s*원")
_NUM_COMMA = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{4,})\s*원")
_FULL_DATE = re.compile(r"(20\d{2})\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})\s*일?")
_MONTH_DAY = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_REJECT = re.compile(
    r"(환불|환급|반환)[^.]{0,12}(불가|어렵|안\s*됨|안\s*되|불가능|하지\s*않|할\s*수\s*없)"
    r"|거절|불가합니다|어렵습니다|환불\s*안\s*내?드?립?니다"
)
_ACCEPT = re.compile(
    r"(환불|환급|반환|지급|송금|이체|처리)[^.]{0,12}(해\s*드리|드리겠|하겠|할\s*예정|완료|진행)|돌려\s*드리"
)
_CONDITIONS: list[tuple[str, re.Pattern[str]]] = [
    ("penalty_or_fee", re.compile(r"위약금|수수료|공제")),
    ("transfer_only", re.compile(r"양도만|양도로만|양수인")),
    ("pause_only", re.compile(r"휴회만|연기만|휴회로")),
    ("bank_transfer", re.compile(r"계좌|이체|입금")),
    ("card_cancel", re.compile(r"카드\s*취소|카드사")),
    ("extra_docs", re.compile(r"신분증|본인\s*확인|계약서|영수증|증빙")),
]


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


def extract_amounts(text: str) -> list[dict[str, Any]]:
    found: list[tuple[int, int, str]] = []
    for m in _NUM_COMMA.finditer(text):
        found.append((m.start(), int(m.group(1).replace(",", "")), m.group(0)))
    for m in _NUM_KO.finditer(text):
        found.append((m.start(), int(round(float(m.group(1)) * 10_000)), m.group(0)))
    for m in _NUM_CHEON.finditer(text):
        found.append((m.start(), int(m.group(1)) * 1000, m.group(0)))
    found.sort()
    seen: set[tuple[int, int]] = set()
    out: list[dict[str, Any]] = []
    for pos, value, raw in found:
        if any(abs(pos - p) < 3 and v == value for p, v in seen):
            continue
        seen.add((pos, value))
        out.append({"value": value, "raw": raw.strip()})
    return out


def extract_dates(text: str, *, reference: date | None = None) -> list[dict[str, Any]]:
    ref = reference or kst_now().astimezone(KST).date()
    out: list[dict[str, Any]] = []
    taken: list[tuple[int, int]] = []
    for m in _FULL_DATE.finditer(text):
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        out.append({"date": day.isoformat(), "raw": m.group(0)})
        taken.append(m.span())
    for m in _MONTH_DAY.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        month, day_n = int(m.group(1)), int(m.group(2))
        try:
            day = date(ref.year, month, day_n)
        except ValueError:
            continue
        if day < ref:
            try:
                day = date(ref.year + 1, month, day_n)
            except ValueError:
                continue
        out.append({"date": day.isoformat(), "raw": m.group(0)})
    return out


def extract_conditions(text: str) -> list[dict[str, str]]:
    out = []
    for kind, pattern in _CONDITIONS:
        m = pattern.search(text)
        if m:
            out.append({"kind": kind, "text": m.group(0)})
    return out


def _links(store) -> list[dict[str, Any]]:
    rows = [body for _id, _v, body in store.list_docs(LINK)]
    return sorted(rows, key=lambda r: r.get("created_at", ""), reverse=True)


def _find_link_by_thread(store, thread_id: str) -> dict[str, Any] | None:
    for link in _links(store):
        if link.get("thread_id") == thread_id and link.get("status") == "active":
            return link
    return None


def _replies(store, *, link_id: str | None = None, thread_id: str | None = None) -> list[dict]:
    rows = [body for _id, _v, body in store.list_docs(REPLY)]
    if link_id:
        rows = [r for r in rows if r.get("link_id") == link_id]
    if thread_id:
        rows = [r for r in rows if r.get("thread_id") == thread_id]
    return sorted(rows, key=lambda r: r.get("received_at") or "", reverse=True)


def create_link(store, body: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Gmail 스레드를 사건·목표에 연결한다. 같은 스레드가 다른 곳에 이미 연결돼 있으면 409."""
    from app.tasks import lifecycle as lc

    thread_id = str(body.get("thread_id") or "").strip()
    if not thread_id or len(thread_id) > 240:
        raise ReplyError(422, "invalid_thread", "thread_id(스레드 ID)가 필요해요")
    case_id = body.get("case_id") or None
    goal_id = body.get("goal_id") or None
    pass_id = body.get("pass_id") or None

    goal = None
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

    existing = _find_link_by_thread(store, thread_id)
    if existing is not None:
        same = (
            existing.get("case_id") == case_id
            and existing.get("goal_id") == goal_id
            and existing.get("pass_id") == pass_id
        )
        if same:
            return existing, False
        raise ReplyError(
            409,
            "thread_already_linked",
            "이 스레드는 다른 사건·목표에 이미 연결돼 있어요",
            existing_link_id=existing["link_id"],
        )

    at = kst_now()
    link = {
        "link_id": new_id("glink"),
        "thread_id": thread_id,
        "pass_id": str(pass_id) if pass_id else None,
        "case_id": str(case_id) if case_id else None,
        "goal_id": str(goal_id) if goal_id else None,
        "draft_id": body.get("draft_id") or None,
        "status": "active",
        "message_ids": [],
        "created_at": at.isoformat(),
        "updated_at": at.isoformat(),
        "last_reply_at": None,
        "last_status": "no_reply",
    }
    with store.lock:
        store.put_doc(LINK, link["link_id"], link, expected_version=0)
    return link, True


def _baseline(store, link: dict[str, Any]) -> dict[str, Any]:
    from app.passes import refund_check as rc
    from app.verify.money import summarize

    case = store.get_case(link["case_id"]) if link.get("case_id") else None
    p = store.get_pass(link["pass_id"]) if link.get("pass_id") else None
    if p is None and case is not None:
        p = store.get_pass(case.pass_id)
    check = rc.get_check(store, case.case_id) if case is not None else None
    money = summarize(p) if p is not None else None
    remaining = None
    if check is not None and check.remaining_amount is not None:
        remaining = check.remaining_amount
    elif money is not None and money.unused_value is not None:
        remaining = money.unused_value
    return {
        "case_id": case.case_id if case else None,
        "pass_id": p.pass_id if p else None,
        "remaining_amount": remaining,
        "remaining_source": (
            "환불 확인 기록(남은 금액)"
            if check is not None and check.remaining_amount is not None
            else "이용권 남은 값 단순 환산"
            if money is not None
            else None
        ),
        "expected_refund_on": check.expected_refund_on.isoformat() if check else None,
        "refund_status": str(check.status.value) if check else None,
    }


def analyze_reply(text: str, baseline: dict[str, Any], *, received_at: datetime) -> dict[str, Any]:
    """답변 본문을 기존 요청·계약 기준과 비교한다 (읽기 전용 계산)."""
    amounts = extract_amounts(text)
    dates = extract_dates(text, reference=received_at.astimezone(KST).date())
    conditions = extract_conditions(text)
    rejected = bool(_REJECT.search(text))
    accepts = bool(_ACCEPT.search(text))
    base_amount = baseline.get("remaining_amount")
    expected_on = baseline.get("expected_refund_on")

    signals: list[str] = []
    status = "needs_review"
    amount_match: str | None = None
    if rejected:
        status = "rejected"
        signals.append("rejected")
    else:
        if amounts:
            accepted_amount = max(a["value"] for a in amounts)
            if base_amount is not None:
                if accepted_amount >= base_amount:
                    status = "accepted"
                    amount_match = "full"
                elif accepted_amount > 0:
                    status = "partial_accept"
                    amount_match = "partial"
            else:
                status = "accepted" if accepts else "needs_review"
                amount_match = "baseline_unknown" if not accepts else "full_or_unknown"
            signals.append("amount")
        date_changed = False
        if dates:
            new_on = dates[0]["date"]
            if expected_on != new_on:
                date_changed = True
                signals.append("date_changed")
                if status in ("needs_review",):
                    status = "deadline_changed"
        if accepts and not amounts and not date_changed and status == "needs_review":
            status = "accepted"
            signals.append("accepted_without_amount")
        if conditions:
            signals.append("conditions")

    suggested_h9 = None
    if status == "accepted":
        suggested_h9 = "received"
    elif status == "partial_accept":
        suggested_h9 = "partial"
    suggested_action = {
        "accepted": "답변 내용을 확인하고, 실제 입금을 확인했다면"
        " 환불 확인 응답에 '다 받았어요'로 기록해 주세요.",
        "partial_accept": "받은 금액을 확인한 뒤 환불 확인 응답에"
        " '일부만 받았어요'와 금액을 기록해 주세요.",
        "rejected": "거절 사유를 확인하고 추가 요청서 준비·카드사 할부 항변·"
        "1372 상담 경로를 검토해 보세요.",
        "deadline_changed": "새로 제시된 기한을 환불 예정일로 다시 등록해 계속 추적할 수 있어요.",
        "needs_review": "금액·기한이 분명하지 않아요. 원문을 직접 확인하고"
        " 환불 확인 응답으로 기록해 주세요.",
    }[status]
    return {
        "extracted": {"amounts": amounts, "dates": dates, "conditions": conditions},
        "comparison": {
            "baseline_amount": base_amount,
            "baseline_amount_source": baseline.get("remaining_source"),
            "baseline_expected_refund_on": expected_on,
            "amount_difference": (
                amounts[0]["value"] - base_amount if amounts and base_amount is not None else None
            ),
            "date_changed": bool(dates) and expected_on != dates[0]["date"],
            "amount_match": amount_match,
        },
        "classification": status,
        "signals": signals,
        "rejected": rejected,
        "accepts": accepts,
        "suggested_h9_response": suggested_h9,
        "suggested_action": suggested_action,
        "applied_to_refund_check": False,
        "auto_sent": False,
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
    """답변 하나를 분석·저장한다. 같은 message_id는 다시 분석하지 않는다 (duplicate=True)."""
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
        return existing[1], False
    _check_connector(store)

    link = _find_link_by_thread(store, thread_id)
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
    baseline = _baseline(store, link)
    analysis = analyze_reply(text, baseline, received_at=moment)
    reply_id = f"grep-{hashlib.sha256(message_id.encode('utf-8')).hexdigest()[:12]}"
    reply = {
        "reply_id": reply_id,
        "message_id": message_id,
        "thread_id": thread_id,
        "link_id": link["link_id"],
        "case_id": link.get("case_id"),
        "goal_id": link.get("goal_id"),
        "pass_id": link.get("pass_id"),
        "sender": _mask(str(body.get("sender") or ""))[:200] or None,
        "subject": _mask(str(body.get("subject") or ""))[:200] or None,
        "body_excerpt": _mask(text)[:1200],
        "received_at": moment.isoformat(),
        "recorded_at": kst_now().isoformat(),
        "baseline": baseline,
        **analysis,
        "prepared_draft_id": None,
    }
    with store.lock:
        store.put_doc(REPLY, message_id, reply, expected_version=0)
        link["message_ids"] = [*link.get("message_ids", []), message_id][-50:]
        link["last_reply_at"] = reply["received_at"]
        link["last_status"] = reply["classification"]
        link["updated_at"] = reply["recorded_at"]
        store.put_doc(LINK, link["link_id"], link)
    return reply, True


def list_links(store) -> list[dict[str, Any]]:
    """연결 목록 + 답변 상태 요약. 답변이 없으면 no_reply."""
    out: list[dict[str, Any]] = []
    for link in _links(store):
        rows = _replies(store, link_id=link["link_id"])
        out.append(
            {
                **link,
                "reply_count": len(rows),
                "reply_status": rows[0]["classification"] if rows else "no_reply",
                "last_reply": None
                if not rows
                else {
                    "reply_id": rows[0]["reply_id"],
                    "message_id": rows[0]["message_id"],
                    "classification": rows[0]["classification"],
                    "received_at": rows[0]["received_at"],
                    "summary": _summary_line(rows[0]),
                },
            }
        )
    return out


def thread_status(store, thread_id: str) -> dict[str, Any]:
    """스레드 하나의 답변 상태. 답변이 없으면 status=no_reply."""
    link = _find_link_by_thread(store, thread_id)
    if link is None:
        raise ReplyError(404, "thread_not_linked", "이 Gmail 스레드는 연결돼 있지 않아요")
    rows = _replies(store, thread_id=thread_id)
    return {
        "thread_id": thread_id,
        "link_id": link["link_id"],
        "status": rows[0]["classification"] if rows else "no_reply",
        "reply_count": len(rows),
        "replies": rows,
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


def prepare_request(store, reply_id: str) -> dict[str, Any]:
    """답변 뒤 필요한 추가 요청서를 기존 prepare_re_request로 '초안'만 준비한다."""
    from fastapi.responses import JSONResponse

    from app.api.refunds import prepare_re_request

    hit = None
    for _id, _v, body in store.list_docs(REPLY):
        if body.get("reply_id") == reply_id or body.get("message_id") == reply_id:
            hit = (_id, body)
            break
    if hit is None:
        raise ReplyError(404, "reply_not_found", "답변 기록을 찾지 못했어요")
    doc_id, reply = hit
    if reply.get("prepared_draft_id"):
        existing = store.get_draft(reply["prepared_draft_id"])
        if existing is not None and existing.status.value == "pending_approval":
            raise ReplyError(
                409,
                "pending_draft",
                "이미 추가 요청서 초안이 준비돼 있어요",
                draft_id=existing.draft_id,
            )
    if reply["classification"] == "accepted":
        raise ReplyError(409, "not_needed", "수락 답변이면 추가 요청서를 준비하지 않아요")
    if not reply.get("case_id"):
        raise ReplyError(409, "no_case", "이 답변은 사건과 연결돼 있지 않아요")
    out = prepare_re_request(reply["case_id"], store)
    if isinstance(out, JSONResponse):  # type: ignore[arg-type]
        import json

        payload = json.loads(out.body.decode("utf-8"))
        raise ReplyError(
            out.status_code,
            payload.get("error", "conflict"),
            payload.get("detail", "추가 요청서를 준비하지 못했어요"),
            **{k: v for k, v in payload.items() if k not in ("error", "detail")},
        )
    draft_id = out.draft_id
    quote_line = _summary_line(reply)
    with store.lock:
        reply["prepared_draft_id"] = draft_id
        reply["prepared_at"] = kst_now().isoformat()
        reply["prepared_reason"] = quote_line
        store.put_doc(REPLY, doc_id, reply)
    return {
        "reply_id": reply["reply_id"],
        "case_id": reply.get("case_id"),
        "draft_id": draft_id,
        "draft_status": "pending_approval",
        "auto_sent": False,
        "note": "초안만 준비했어요. 보내려면 사용자가 요청서를 확인하고 직접 승인해야 해요",
    }
