"""E. 상대방 답변 기반 실제 후속 관리.

Gmail 스레드를 계약·사건·맡긴 일(goal)에 연결하고, 상대방 답변에서 금액·날짜·조건을 뽑아
기존 요청과 대조한 뒤 **사용자가 확인한 변경만** 계획에 반영한다.

- 스레드↔사건 연결: gmail_thread_link 문서. 다른 사건에 연결된 스레드의 메시지는 적용하지 않는다
- 답변 분류: no_reply · full_accept · partial_accept · rejection · deadline_change · unclear
- 금액은 기존 요청서(보낸 요청서 본문·환불 예정액·남은 금액)와 대조한다
- 출처 신뢰: 업체 도메인 + DKIM 정렬(official) 또는 사용자가 직접 붙여넣은 답변(user_confirmed)만
  신뢰한다. 개인 메일·도메인 불일치(위조 의심)는 적용하지 않고 경고만 남긴다
- 같은 message_id 는 한 번만 기록한다 (중복 방지)
- 확인(confirm) 시에만 반영: 부분 수락 금액은 reply_settlement, 기한 변경은 기존 환불 예정일
  (H9 refund-plan)을 바꾼다. 반영 전에는 어떤 계획 문서도 바꾸지 않는다
- 후속 요청서는 기존 re-request 로 준비만 하고(승인 대기) 외부 발송은 하지 않는다
- Google 연결 토큰이 만료·철회돼 다시 연결이 필요하면 409 connector_reconnect_required 로 알린다
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.connectors import tokens as conn_tokens
from app.connectors.gmail import source_trust_for
from app.passes import refund_check as rc
from app.schemas import DraftStatus, NoticeSourceTrust, RecordKind
from app.v15.common import as_date, now_kst, parse_won

THREAD = "gmail_thread_link"  # doc_id = thread_id
REPLY = "counterparty_reply"  # doc_id = message_id
SETTLEMENT = "reply_settlement"  # doc_id = case_id

CLASSES = ("no_reply", "full_accept", "partial_accept", "rejection", "deadline_change", "unclear")

_REJECT_RE = re.compile(r"거절|불가|어렵|곤란|안\s*(?:됩니다|돼요|되요)|불가능|응할\s*수\s*없")
_ACCEPT_RE = re.compile(
    r"환불해|환급해|처리해\s*드리|가능합니다|가능해요|해\s*드리겠|드리겠습니다|입금해\s*드리"
)
_CONDITION_WORDS = (
    "위약금",
    "조건",
    "할부",
    "카드사",
    "승계",
    "양도",
    "연장",
    "휴회",
    "기한",
    "분할",
    "법적",
    "본사",
    "지점",
)
_MONEY_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(만\s*원|만원|원)")
_FULL_DATE = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*일?")
_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")
# 조건 문구도 같은 규칙으로 뽑는다 (금액·날짜와 함께 #101·v15가 같은 추출 결과를 쓴다)
_CONDITION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("penalty_or_fee", re.compile(r"위약금|수수료|공제")),
    ("transfer_only", re.compile(r"양도만|양도로만|양수인")),
    ("pause_only", re.compile(r"휴회만|연기만|휴회로")),
    ("bank_transfer", re.compile(r"계좌|이체|입금")),
    ("card_cancel", re.compile(r"카드\s*취소|카드사")),
    ("extra_docs", re.compile(r"신분증|본인\s*확인|계약서|영수증|증빙")),
)


class ReplyError(Exception):
    def __init__(self, status: int, code: str, detail: str, extra: dict | None = None) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail
        self.extra = extra or {}


def _iso(dt: datetime | None = None) -> str:
    return (dt or now_kst()).isoformat()


# ---------------------------------------------------------------- 연결


def connector_state(store) -> dict[str, Any]:
    st = conn_tokens.token_status(store, "google")
    if st.get("connected") and st.get("needs_reauth"):
        return {
            "connected": True,
            "needs_reauth": True,
            "reauth_reason": st.get("reauth_reason"),
            "reconnect_url": "/api/connectors/google/connect",
            "message": "Google 연결 권한이 만료·철회됐어요. 다시 연결해 주세요",
        }
    return {
        "connected": bool(st.get("connected")),
        "needs_reauth": False,
        "reauth_reason": None,
        "reconnect_url": "/api/connectors/google/connect",
    }


def link_thread(
    store,
    *,
    thread_id: str,
    case_id: str | None = None,
    pass_id: str | None = None,
    goal_id: str | None = None,
    by: str = "user",
    at: datetime | None = None,
) -> dict[str, Any]:
    """Gmail 스레드를 사건·이용권·맡긴 일에 연결한다. 이미 다른 사건에 묶여 있으면 409."""
    if not thread_id.strip():
        raise ReplyError(422, "thread_id_required", "thread_id가 필요해요")
    at = at or now_kst()
    with store.lock:
        if case_id is not None:
            case = store.get_case(case_id)
            if case is None:
                raise ReplyError(404, "case_not_found", f"사건 없음: {case_id}")
            pass_id = pass_id or case.pass_id
        elif pass_id is not None and store.get_pass(pass_id) is None:
            raise ReplyError(404, "pass_not_found", f"이용권 없음: {pass_id}")
        if pass_id is None and goal_id is None:
            raise ReplyError(422, "target_required", "사건·이용권·맡긴 일 중 하나는 연결해야 해요")
        if goal_id is not None:
            from app.tasks import lifecycle as lc

            hit = lc.get_goal(store, goal_id)
            if hit is None:
                raise ReplyError(404, "goal_not_found", f"맡긴 일 없음: {goal_id}")
            pass_id = pass_id or hit[1].get("pass_id")
        cur = store.get_doc(THREAD, thread_id)
        if cur is not None and cur[1].get("case_id") not in (None, case_id):
            raise ReplyError(
                409,
                "thread_already_linked",
                "이 스레드는 다른 사건에 연결돼 있어요",
                {"linked_case_id": cur[1].get("case_id")},
            )
        body = {
            "thread_id": thread_id,
            "case_id": case_id,
            "pass_id": pass_id,
            "goal_id": goal_id,
            "linked_by": by,
            "linked_at": _iso(at),
            "updated_at": _iso(at),
        }
        store.put_doc(THREAD, thread_id, body)
        return body


def get_thread_link(store, thread_id: str) -> dict[str, Any] | None:
    hit = store.get_doc(THREAD, thread_id)
    return dict(hit[1]) if hit else None


# ---------------------------------------------------------------- 답변 추출·분류


def extract_reply(text: str, *, reference: date | None = None) -> dict[str, Any]:
    """답변 원문에서 금액·날짜·조건 단어를 결정적으로 뽑는다 (지어내지 않음)."""
    text = text or ""
    ref = reference or now_kst().date()
    amounts: list[int] = []
    amount_details: list[dict[str, Any]] = []
    for m in _MONEY_RE.finditer(text):
        raw = m.group(1).replace(",", "")
        unit = re.sub(r"\s", "", m.group(2))
        try:
            value = float(raw)
        except ValueError:
            continue
        won = int(round(value * 10000)) if unit.startswith("만") else int(round(value))
        if won not in amounts:
            amounts.append(won)
            amount_details.append({"value": won, "raw": m.group(0).strip()})
    dates: list[str] = []
    date_details: list[dict[str, Any]] = []
    taken: list[tuple[int, int]] = []
    for m in _FULL_DATE.finditer(text):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        taken.append(m.span())
        if d.isoformat() not in dates:
            dates.append(d.isoformat())
            date_details.append({"date": d.isoformat(), "raw": m.group(0).strip()})
    for m in _MONTH_DAY.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        month, day_n = int(m.group(1)), int(m.group(2))
        try:
            d = date(ref.year, month, day_n)
        except ValueError:
            continue
        if d < ref:  # 연도가 없는 날짜는 기준일 다음 해로 본다 (지난 날짜를 마감으로 잡지 않는다)
            try:
                d = date(ref.year + 1, month, day_n)
            except ValueError:
                continue
        if d.isoformat() not in dates:
            dates.append(d.isoformat())
            date_details.append({"date": d.isoformat(), "raw": m.group(0).strip()})
    condition_details: list[dict[str, str]] = []
    for kind, pattern in _CONDITION_PATTERNS:
        m = pattern.search(text)
        if m:
            condition_details.append({"kind": kind, "text": m.group(0)})
    conditions = [c["kind"] for c in condition_details]
    return {
        "amounts": amounts,
        "amount_details": amount_details,
        "dates": dates,
        "date_details": date_details,
        "conditions": conditions,
        "condition_details": condition_details,
    }


def classify_reply(
    text: str | None,
    *,
    requested_amount: int | None = None,
    has_reply: bool = True,
    reference: date | None = None,
) -> dict[str, Any]:
    """상대방 답변 분류. 금액이 있으면 요청 금액과 비교한다."""
    if not has_reply or not (text or "").strip():
        return {
            "classification": "no_reply",
            "requested_amount": requested_amount,
            "offered_amount": None,
            "date": None,
            "conditions": [],
            "amounts": [],
            "dates": [],
            "amount_details": [],
            "date_details": [],
            "condition_details": [],
            "basis": "아직 상대방 답변이 없어요",
        }
    text = str(text)
    ex = extract_reply(text, reference=reference)
    amounts, dates = ex["amounts"], ex["dates"]
    reject_hit = bool(_REJECT_RE.search(text))
    accept_hit = bool(_ACCEPT_RE.search(text))
    offered: int | None = None

    if amounts:
        offered = amounts[0]
        if requested_amount is not None:
            if offered >= requested_amount and accept_hit:
                cls = "full_accept"
            elif offered < requested_amount:
                cls = "partial_accept"
            elif offered >= requested_amount:
                cls = "full_accept" if not reject_hit else "unclear"
            else:  # pragma: no cover
                cls = "unclear"
        else:
            cls = "partial_accept" if reject_hit or accept_hit else "unclear"
    elif reject_hit:
        cls = "rejection"
    elif dates and any(w in text for w in ("까지", "변경", "미루", "다음", "연기", "예정")):
        cls = "deadline_change"
    elif accept_hit:
        cls = "full_accept" if requested_amount is None else "unclear"
    else:
        cls = "unclear"

    basis = {
        "no_reply": "답변 없음",
        "full_accept": "요청 금액 전부를 수락하는 답변",
        "partial_accept": "요청보다 적은 금액을 제안하는 답변",
        "rejection": "거절하는 답변",
        "deadline_change": "기한을 바꾸자는 답변",
        "unclear": "금액·날짜가 분명하지 않아 해석하지 않았어요",
    }[cls]
    if cls == "full_accept" and offered is None:
        basis = "금액 언급 없이 수락으로 읽히는 답변 — 금액 확인 필요"
    return {
        "classification": cls,
        "requested_amount": requested_amount,
        "offered_amount": offered if cls in ("full_accept", "partial_accept") else None,
        "date": dates[0] if cls == "deadline_change" and dates else None,
        "conditions": ex["conditions"],
        "amounts": amounts,
        "dates": dates,
        "amount_details": ex["amount_details"],
        "date_details": ex["date_details"],
        "condition_details": ex["condition_details"],
        "basis": basis,
    }


def _requested_amount(store, case_id: str) -> dict[str, Any]:
    """기존 요청과 대조할 금액: 환불 확인 문서(예상·남은 금액) → 보낸 요청서 본문."""
    chk = rc.get_check(store, case_id)
    if chk is not None:
        left = (
            chk.remaining_amount if chk.remaining_amount is not None else chk.expected_refund_amount
        )
        return {
            "amount": left,
            "received_so_far": chk.received_amount,
            "source": "refund_check",
            "expected_on": chk.expected_refund_on.isoformat(),
        }
    case = store.get_case(case_id)
    if case is not None:
        for d in reversed(store.drafts_of(case)):
            if d.status in (
                DraftStatus.MOCK_SENT,
                DraftStatus.APPROVED,
                DraftStatus.PENDING_APPROVAL,
            ):
                amt = parse_won(d.body)
                if amt is not None:
                    return {"amount": amt, "received_so_far": None, "source": f"draft:{d.draft_id}"}
    return {"amount": None, "received_so_far": None, "source": None}


# ---------------------------------------------------------------- 답변 접수·평가


def assess_reply(
    store,
    *,
    message_id: str,
    thread_id: str | None = None,
    case_id: str | None = None,
    sender: str = "",
    subject: str = "",
    authentication_results: str | None = None,
    text: str = "",
    source_trust: str | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """상대방 답변 1건을 기록하고 기존 요청과 대조한다 (계획은 아직 바꾸지 않음)."""
    if not message_id.strip():
        raise ReplyError(422, "message_id_required", "message_id가 필요해요")
    at = at or now_kst()
    with store.lock:
        dup = store.get_doc(REPLY, message_id)
        if dup is not None:
            return {**dup[1], "duplicate": True}

        warnings: list[str] = []
        link = get_thread_link(store, thread_id) if thread_id else None
        if case_id is None and link is not None:
            case_id = link.get("case_id")
        if case_id is not None:
            case = store.get_case(case_id)
            if case is None:
                raise ReplyError(404, "case_not_found", f"사건 없음: {case_id}")
            if link is not None and link.get("case_id") not in (None, case_id):
                # 다른 사건에 연결된 스레드 → 적용하지 않음
                body = _store_untrusted(
                    store,
                    message_id,
                    thread_id,
                    case_id,
                    sender,
                    text,
                    at,
                    reason="mismatched_thread",
                    warning=f"이 스레드는 다른 사건({link.get('case_id')})에 연결돼 있어요",
                )
                return {**body, "duplicate": False}
        elif link is not None:
            case_id = link.get("case_id")

        # 출처 신뢰
        if source_trust == "user_confirmed":
            trust = "user_confirmed"
            trusted = True
        else:
            trust_enum = source_trust_for(sender, subject, authentication_results)
            trust = trust_enum.value
            trusted = trust_enum is NoticeSourceTrust.OFFICIAL
            if trust_enum is NoticeSourceTrust.SMS:
                warnings.append("개인 메일·문자 전달로 온 답변은 공식 출처로 확인되지 않았어요")
            elif trust_enum is NoticeSourceTrust.COMMUNITY:
                warnings.append("보낸이 도메인과 인증(DKIM)이 맞지 않아 위조 가능성이 있어요")

        if case_id is None:
            body = _store_untrusted(
                store,
                message_id,
                thread_id,
                None,
                sender,
                text,
                at,
                reason="no_linked_case",
                warning="답변을 연결할 사건이 없어요. 스레드를 사건에 연결해 주세요",
            )
            return {**body, "duplicate": False}

        req = _requested_amount(store, case_id)
        cls = classify_reply(
            text, requested_amount=req["amount"], reference=at.astimezone(now_kst().tzinfo).date()
        )
        decision = _decide_on_request(cls, req)

        body = {
            "message_id": message_id,
            "thread_id": thread_id,
            "case_id": case_id,
            "pass_id": link.get("pass_id") if link else None,
            "goal_id": link.get("goal_id") if link else None,
            "sender": sender,
            "source_trust": trust,
            "trusted": trusted,
            "request": req,
            "classification": cls["classification"],
            "extracted": cls,
            "comparison": decision,
            "applied": False,
            "status": "needs_confirmation"
            if trusted and cls["classification"] != "no_reply"
            else "flagged",
            "warnings": warnings,
            "text_excerpt": " ".join((text or "").split())[:400],
            "received_at": _iso(at),
            "history": [{"at": _iso(at), "action": "assessed", "detail": cls["basis"]}],
        }
        if not trusted:
            body["warnings"] = [*warnings, "출처가 확인되지 않아 계획에 반영하지 않았어요"]
        store.put_doc(REPLY, message_id, body)
        store.record(
            RecordKind.DECIDED,
            f"상대방 답변 접수: {cls['classification']} ({cls['basis']})"
            + ("" if trusted else " · 출처 미확인"),
            case_id,
        )
        return {**body, "duplicate": False}


def _store_untrusted(store, message_id, thread_id, case_id, sender, text, at, *, reason, warning):
    body = {
        "message_id": message_id,
        "thread_id": thread_id,
        "case_id": case_id,
        "sender": sender,
        "source_trust": "rejected",
        "trusted": False,
        "classification": classify_reply(text, reference=at.astimezone(now_kst().tzinfo).date())[
            "classification"
        ],
        "extracted": classify_reply(text, reference=at.astimezone(now_kst().tzinfo).date()),
        "request": None,
        "comparison": {"relation": "not_applied", "reason": reason},
        "applied": False,
        "status": "flagged",
        "warnings": [warning],
        "text_excerpt": " ".join((text or "").split())[:400],
        "received_at": _iso(at),
        "history": [{"at": _iso(at), "action": "flagged", "detail": reason}],
    }
    store.put_doc(REPLY, message_id, body)
    return body


def _decide_on_request(cls: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """답변 분류를 기존 요청과 대조한 결과."""
    kind = cls["classification"]
    req_amt = req.get("amount")
    offered = cls.get("offered_amount")
    if kind == "no_reply":
        return {"relation": "no_change", "detail": "답변이 없어 계획을 바꾸지 않아요"}
    if kind == "rejection":
        return {"relation": "rejected", "detail": "상대가 거절했어요. 다음 후속 단계를 검토해요"}
    if kind == "deadline_change":
        return {
            "relation": "deadline_changed",
            "new_date": cls.get("date"),
            "detail": f"상대가 기한을 {cls.get('date') or '미상'}로 바꾸자고 해요",
        }
    if kind == "full_accept":
        if offered is None or req_amt is None:
            return {
                "relation": "needs_amount_check",
                "detail": "금액이 확인되지 않아 확정하지 않아요",
            }
        if offered != req_amt:
            return {
                "relation": "amount_mismatch",
                "detail": f"요청 금액({req_amt:,}원)과 달라 확인이 필요해요",
            }
        return {
            "relation": "full_agreed",
            "amount": offered,
            "detail": f"요청 금액 {offered:,}원 전부를 수락했어요",
        }
    if kind == "partial_accept":
        if offered is None:
            return {
                "relation": "needs_amount_check",
                "detail": "금액이 확인되지 않아 확정하지 않아요",
            }
        if req_amt is not None and offered >= req_amt:
            return {"relation": "amount_mismatch", "detail": "요청 금액보다 큰 금액이에요"}
        remaining_after = req_amt - offered if req_amt is not None else None
        return {
            "relation": "partial_agreed",
            "amount": offered,
            "remaining_after": remaining_after,
            "detail": (
                f"요청 {req_amt:,}원 중 {offered:,}원만 제안했어요 (남은 {remaining_after:,}원)"
                if remaining_after is not None
                else f"{offered:,}원을 제안했어요"
            ),
        }
    return {"relation": "unclear", "detail": "답변 내용이 분명하지 않아 해석하지 않았어요"}


# ---------------------------------------------------------------- 사용자 확인·반영


def confirm_reply(
    store,
    message_id: str,
    *,
    confirm: bool = True,
    amount: int | None = None,
    new_date: date | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """사용자가 확인한 답변 변경만 계획에 반영한다."""
    at = at or now_kst()
    with store.lock:
        hit = store.get_doc(REPLY, message_id)
        if hit is None:
            raise ReplyError(404, "reply_not_found", f"답변 없음: {message_id}")
        body = dict(hit[1])
        if not confirm:
            body.update({"status": "dismissed", "applied": False, "updated_at": _iso(at)})
            body["history"] = [*body.get("history", []), {"at": _iso(at), "action": "dismissed"}]
            store.put_doc(REPLY, message_id, body)
            return body
        if not body.get("trusted"):
            raise ReplyError(
                409, "untrusted_source", "출처가 확인되지 않은 답변은 계획에 반영할 수 없어요"
            )
        if body.get("applied"):
            return {**body, "duplicate_confirm": True}
        case_id = body.get("case_id")
        rel = (body.get("comparison") or {}).get("relation")
        applied: dict[str, Any] = {"relation": rel}

        if rel in ("partial_agreed", "full_agreed"):
            agreed = int(amount if amount is not None else (body["comparison"].get("amount") or 0))
            req = body.get("request") or {}
            req_amount = req.get("amount")
            if agreed <= 0:
                raise ReplyError(422, "invalid_amount", "수락할 금액이 0원이에요")
            if body["comparison"].get("amount") is not None and amount is None:
                agreed = int(body["comparison"]["amount"])
            chk = rc.get_check(store, case_id)
            if chk is None:
                raise ReplyError(
                    409, "no_refund_plan", "환불 예정일이 기록되지 않아 반영할 수 없어요"
                )
            if chk.status.value == "received":
                raise ReplyError(409, "already_resolved", "이미 환불을 다 받은 사건이에요")
            received = int(chk.received_amount or 0)
            # 이번에 주겠다는 금액이 요청한 남은 금액 전부면 최종 합의, 아니면 일부 지급 약속.
            # 일부 지급 약속이어도 원래 예상 금액과 남은 금액(예: 162만 원)은 그대로 유지한다
            final = req_amount is not None and agreed >= req_amount
            original = chk.expected_refund_amount
            target = agreed if final else (original if original is not None else req_amount)
            remaining_after = max(int(target) - received, 0) if target is not None else None
            settlement = {
                "case_id": case_id,
                "pass_id": chk.pass_id,
                "message_id": message_id,
                "promised_amount": agreed,
                "final_settlement": bool(final),
                "target_amount": target,
                "original_expected_amount": original,
                "requested_remaining": req_amount,
                "already_received": received,
                "remaining_after_agreement": remaining_after,
                "confirmed_at": _iso(at),
            }
            store.put_doc(SETTLEMENT, case_id, settlement)
            tail = (
                f" · 기준 금액 {target:,}원, 남은 {remaining_after:,}원"
                if target is not None and remaining_after is not None
                else ""
            )
            store.record(
                RecordKind.DECIDED,
                f"상대방 답변 확인: {agreed:,}원 지급 약속"
                + (" (최종 합의)" if final else " (일부 — 나머지 금액은 그대로 챙겨요)")
                + tail,
                case_id,
            )
            applied.update(
                {
                    "settlement": settlement,
                    "final_settlement": bool(final),
                    "remaining_after_agreement": remaining_after,
                }
            )

        elif rel == "deadline_changed":
            target = new_date or as_date((body.get("comparison") or {}).get("new_date"))
            if target is None:
                raise ReplyError(
                    422,
                    "date_required",
                    "새 기한 날짜가 답변에서 확인되지 않았어요. 새 날짜를 정해 주세요",
                )
            from app.api import refunds as refunds_api

            res = refunds_api.put_refund_plan(
                case_id, refunds_api.RefundPlanIn(expected_refund_on=target), store
            )
            if not hasattr(res, "case_id"):
                # JSONResponse(409/422)
                detail = getattr(res, "body", b"")
                raise ReplyError(
                    409,
                    "cannot_change_deadline",
                    "환불 예정일을 바꿀 수 없어요",
                    {
                        "detail": detail.decode("utf-8", "ignore")
                        if isinstance(detail, bytes)
                        else str(detail)
                    },
                )
            applied.update({"new_expected_refund_on": target.isoformat()})
            store.record(
                RecordKind.DECIDED,
                f"상대방 답변으로 환불 예정일 변경: {target.isoformat()}",
                case_id,
            )
        elif rel == "rejected":
            applied.update({"detail": "거절 확인. 계획은 바꾸지 않고 후속 단계 안내만 남겨요"})
        elif rel in ("needs_amount_check", "amount_mismatch", "unclear"):
            raise ReplyError(
                422,
                "needs_manual_check",
                "답변만으로 확정할 수 없어요. 금액·날짜를 직접 확인해 주세요",
            )
        else:
            applied.update({"detail": "계획 변경 없음"})

        body.update(
            {
                "status": "confirmed",
                "applied": rel in ("partial_agreed", "full_agreed", "deadline_changed"),
                "applied_detail": applied,
                "confirmed_at": _iso(at),
                "updated_at": _iso(at),
                "history": [
                    *body.get("history", []),
                    {"at": _iso(at), "action": "confirmed", "detail": applied.get("detail") or rel},
                ],
            }
        )
        store.put_doc(REPLY, message_id, body)
        return body


def get_settlement(store, case_id: str) -> dict[str, Any] | None:
    hit = store.get_doc(SETTLEMENT, case_id)
    return dict(hit[1]) if hit else None


def plan_basis(store, case_id: str) -> dict[str, Any]:
    """재계획 기준: 합의금(있으면) · 실제 수령액 · 남은 금액."""
    chk = rc.get_check(store, case_id)
    settlement = get_settlement(store, case_id)
    received = int(chk.received_amount or 0) if chk is not None else 0
    if settlement is not None:
        target = settlement.get("target_amount")
        if target is None and chk is not None:
            target = chk.expected_refund_amount
        source = "reply_settlement"
    elif chk is not None:
        target = chk.expected_refund_amount
        source = "refund_check"
    else:
        target = None
        source = None
    remaining = max(int(target) - received, 0) if target is not None else None
    return {
        "case_id": case_id,
        "source": source,
        "target_amount": target,
        "received_amount": received,
        "remaining_amount": remaining,
        "promised_amount": settlement.get("promised_amount") if settlement else None,
        "final_settlement": settlement.get("final_settlement") if settlement else None,
        "settlement": settlement,
        "confirmed": settlement is not None or (chk is not None and chk.responded_at is not None),
    }


# ---------------------------------------------------------------- 후속 요청서 준비


def prepare_followup(store, case_id: str, *, at: datetime | None = None) -> dict[str, Any]:
    """남은 금액이 있을 때 다시 요청서를 준비한다 (승인 대기까지 · 발송 없음)."""
    at = at or now_kst()
    with store.lock:
        case = store.get_case(case_id)
        if case is None:
            raise ReplyError(404, "case_not_found", f"사건 없음: {case_id}")
        basis = plan_basis(store, case_id)
        if basis["target_amount"] is not None and (basis["remaining_amount"] or 0) <= 0:
            raise ReplyError(
                409, "nothing_remaining", "남은 금액이 없어 후속 요청서를 만들지 않아요"
            )
        from app.api import refunds as refunds_api

        res = refunds_api.prepare_re_request(case_id, store)
        if isinstance(res, dict) or hasattr(res, "draft_id"):
            draft = res
            created = True
        else:
            import json as _json

            payload = {}
            try:
                payload = _json.loads(bytes(res.body).decode("utf-8"))
            except Exception:  # noqa: BLE001
                payload = {}
            code = payload.get("error")
            if code == "pending_draft":
                draft = store.get_draft(payload.get("draft_id"))
                created = False
            elif code == "no_sent_draft":
                raise ReplyError(
                    409, "no_sent_draft", "먼저 보낸 요청서가 있어야 후속 요청서를 준비할 수 있어요"
                )
            elif code == "already_resolved":
                raise ReplyError(409, "already_resolved", "이미 해결된 이용권이에요")
            else:
                raise ReplyError(409, code or "cannot_prepare", "후속 요청서를 준비할 수 없어요")
    return {
        "case_id": case_id,
        "created": created,
        "status": str(getattr(draft.status, "value", draft.status)),
        "draft": draft.model_dump(mode="json"),
        "outbox_written": False,
        "note": "승인 대기 상태로만 준비했어요. 발송은 사용자가 승인해야 해요",
        "basis": basis,
        "at": _iso(at),
    }


def list_replies(store, *, case_id: str | None = None) -> list[dict[str, Any]]:
    rows = [body for _id, _v, body in store.list_docs(REPLY)]
    if case_id is not None:
        rows = [r for r in rows if r.get("case_id") == case_id]
    return sorted(rows, key=lambda r: r.get("received_at") or "", reverse=True)


def get_reply(store, message_id: str) -> dict[str, Any]:
    hit = store.get_doc(REPLY, message_id)
    if hit is None:
        raise ReplyError(404, "reply_not_found", f"답변 없음: {message_id}")
    return dict(hit[1])


__all__ = [
    "CLASSES",
    "REPLY",
    "ReplyError",
    "SETTLEMENT",
    "THREAD",
    "assess_reply",
    "classify_reply",
    "confirm_reply",
    "connector_state",
    "extract_reply",
    "get_reply",
    "get_settlement",
    "get_thread_link",
    "link_thread",
    "list_replies",
    "plan_basis",
    "prepare_followup",
]
