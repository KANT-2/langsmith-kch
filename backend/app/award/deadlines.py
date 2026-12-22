"""P0-03 실행 가능한 마지막 날짜.

- 이용권 만료일·휴회/양도/연장/해지/자동결제 해지 마감일·환불 요청·환불 후속 확인일을 정리한다.
- 계약서에 적힌 날짜·기간만 계산한다. 명시되지 않은 기한은 추측하지 않고 '미확인'으로 둔다.
- 기한이 바뀌면 목표(next_check_on)·알림 일정·대기 요청서에 무엇이 달라지는지 미리 보여 준다.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now

# (종류, 화면 이름, 조항에서 찾을 키워드)
DEADLINE_TOPICS: list[tuple[str, str, tuple[str, ...]]] = [
    ("refund_request", "환불 요청 마감일", ("환불", "환급")),
    ("refund_followup", "환불 후속 확인일", ("환불", "환급")),
    ("pause_apply", "휴회 신청 마감일", ("휴회", "연기")),
    ("transfer_apply", "양도 신청 마감일", ("양도", "승계")),
    ("extension_apply", "연장 신청 기한", ("연장", "재등록")),
    ("cancellation", "계약 해지 신청 기한", ("해지", "해제")),
    (
        "auto_debit_cancel",
        "자동결제 해지 가능 기한",
        ("자동결제", "자동 결제", "자동갱신", "자동 갱신", "정기결제", "정기 결제"),
    ),
]

ACTION_HINT = {
    "pass_expiry": "만료일 전에 남은 횟수를 다 쓰거나, 휴회·양도·환불 중 무엇을 할지 정해 주세요.",
    "refund_request": "환불 요청서를 정해진 방법(문자·이메일 등 기록이 남는 방법)으로 보내 주세요.",
    "refund_followup": "환불 예정일이 지나면 입금됐는지 확인해 응답해 주세요"
    " (받았어요·일부만·아직·나중에).",
    "pause_apply": "휴회·연기가 필요하면 기한 전에 신청서를 내고 확인해 주세요.",
    "transfer_apply": "양도할 사람이 있다면 사업자 동의와 양도계약서 작성 전에"
    " 기한을 확인해 주세요.",
    "extension_apply": "연장이 가능한지 사업자에게 먼저 확인해 주세요"
    " (기한은 계약서에 명시된 경우만 계산해요).",
    "cancellation": "해지·환불을 하려면 기한 안에 의사를 밝혀 주세요.",
    "auto_debit_cancel": "자동결제를 멈추려면 정해진 기한 전에 카드사·사업자에게 요청해 주세요.",
}

_NUM_UNIT = {"일": 1, "주": 7, "개월": 30}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _add_months(day: date, months: int) -> date:
    """달력 개월 수를 더한다 (월말 보정)."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    # 말일 넘침은 그 달의 마지막 날로 보정
    import calendar

    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def _shift(anchor: date, n: int, unit: str, *, before: bool) -> date:
    if unit == "개월":
        base = _add_months(anchor, n)
        return base - timedelta(days=1) if before else base
    days = n * _NUM_UNIT[unit]
    return anchor - timedelta(days=days) if before else anchor + timedelta(days=days)


_DAYS_BEFORE = re.compile(r"(\d+)\s*(일|주|개월)\s*전(?:까지|에|부터|에는)")
_DAYS_AFTER = re.compile(
    r"(?:만료일?|유효기간|이용기간|행사일?|계약일?)(?:부터|후|이후|기준)?\s*(\d+)\s*(일|주|개월)\s*(?:이내|까지|후|이후|안에|내)"
)
_DAYS_AFTER_ALT = re.compile(
    r"(?:만료|유효기간|이용기간|행사)[^.]{0,8}(?:후|이후|지난\s*뒤)\s*(\d+)\s*(일|주|개월)\s*(?:이내|까지|안에)"
)
_FULL_DATE = re.compile(r"(20\d{2})\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})\s*일?")
_MONTH_DAY = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*(?:까지|전까지|이내)")


_EXPIRY_WORDS = ("만료", "유효기간", "이용기간", "행사", "종료", "계약기간")
_OTHER_ANCHOR_WORDS = ("결제일", "청구일", "시작일", "개시일", "계약일", "신청일", "등록일")


def _anchor_ok(text: str, start: int) -> bool:
    """'N일 전까지'의 기준이 만료일인지 본다.

    결제일·시작일처럼 다른 날짜 기준이면 만료일로 계산하지 않는다.
    """
    prefix = text[max(0, start - 16) : start]
    if any(w in prefix for w in _OTHER_ANCHOR_WORDS) and not any(
        w in prefix for w in _EXPIRY_WORDS
    ):
        return False
    return True


def _parse_explicit(
    text: str, anchor: date | None, signed_on: date
) -> tuple[date | None, str | None]:
    """조항 원문에서 명시된 마감일·기간을 뽑는다.

    못 읽으면 (None, None), 기준 날짜가 만료일이 아니면 (None, "cannot_anchor").
    """
    m = _FULL_DATE.search(text)
    if m:
        try:
            return date(
                int(m.group(1)), int(m.group(2)), int(m.group(3))
            ), f"조항에 적힌 날짜: {m.group(0)}"
        except ValueError:
            pass
    m = _DAYS_BEFORE.search(text)
    if m:
        if not _anchor_ok(text, m.start()):
            return None, "cannot_anchor"
        if anchor is not None:
            n, unit = int(m.group(1)), m.group(2)
            return _shift(anchor, n, unit, before=True), (
                f"만료일 {anchor.isoformat()}에서 {n}{unit} 전"
            )
    m = _DAYS_AFTER.search(text) or _DAYS_AFTER_ALT.search(text)
    if m:
        if not _anchor_ok(text, m.start()):
            return None, "cannot_anchor"
        if anchor is not None:
            n, unit = int(m.group(1)), m.group(2)
            return _shift(
                anchor, n, unit, before=False
            ), f"만료일 {anchor.isoformat()}에서 {n}{unit} 후"
    m = _MONTH_DAY.search(text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        base_year = (anchor or signed_on).year
        try:
            candidate = date(base_year, month, day)
        except ValueError:
            return None, None
        if candidate < signed_on:
            try:
                candidate = date(base_year + 1, month, day)
            except ValueError:
                return None, None
        return candidate, f"조항에 적힌 날짜: {month}월 {day}일까지"
    return None, None


def _status(day: date | None, today: date) -> tuple[str, int | None]:
    if day is None:
        return "unconfirmed", None
    left = (day - today).days
    if left < 0:
        return "passed", left
    if left == 0:
        return "today", 0
    if left <= 7:
        return "due_soon", left
    return "upcoming", left


def _matching_clauses(clauses: list[dict[str, Any]], keywords: tuple[str, ...]) -> list[dict]:
    out = []
    for c in clauses:
        hay = f"{c.get('title') or ''} {c.get('text') or ''}"
        if any(k in hay for k in keywords):
            out.append(c)
    return out


def _clause_rows(store, p) -> list[dict[str, Any]]:
    from app.p0b import ocr_guard

    return list(ocr_guard.get_pass_clauses(store, p).get("clauses") or [])


def _active_check(store, pass_id: str):
    from app.passes import refund_check as rc

    checks = [c for c in rc.list_checks(store) if c.pass_id == pass_id]
    checks = [c for c in checks if str(c.status.value) != "superseded"]
    if not checks:
        return None
    checks.sort(key=lambda c: str(c.updated_at), reverse=True)
    return checks[0]


def compute_deadlines(
    store, p, *, as_of: date | None = None, expiry_override: date | None = None
) -> list[dict[str, Any]]:
    """이용권 하나의 행동 마감일 목록. as_of 기준 상태를 함께 계산한다."""
    today = as_of or kst_now().astimezone(KST).date()
    clauses = _clause_rows(store, p)
    expiry = expiry_override if expiry_override is not None else p.contract.expires_on
    rows: list[dict[str, Any]] = []

    # 1) 이용권 만료일 — 계약서 필드에 있을 때만 확정
    if expiry is not None:
        st, left = _status(expiry, today)
        rows.append(
            {
                "kind": "pass_expiry",
                "label": "이용권 만료일",
                "date": expiry.isoformat(),
                "status": st,
                "days_left": left,
                "is_explicit": True,
                "basis": {
                    "type": "pass_contract",
                    "clause_id": None,
                    "clause_title": None,
                    "quote": f"계약서 만료일 {expiry.isoformat()}",
                    "derivation": "이용권 계약의 만료일(expires_on)",
                },
                "action": ACTION_HINT["pass_expiry"],
            }
        )
    else:
        rows.append(
            {
                "kind": "pass_expiry",
                "label": "이용권 만료일",
                "date": None,
                "status": "unconfirmed",
                "days_left": None,
                "is_explicit": False,
                "basis": {
                    "type": "none",
                    "clause_id": None,
                    "clause_title": None,
                    "quote": None,
                    "derivation": None,
                },
                "action": ACTION_HINT["pass_expiry"],
                "reason": "계약서에 유효기간(만료일)이 적혀 있지 않아 확인할 수 없어요"
                " — 추측하지 않아요",
            }
        )

    check = _active_check(store, p.pass_id)
    for kind, label, keywords in DEADLINE_TOPICS:
        if kind == "refund_followup":
            if check is not None:
                day = check.expected_refund_on
                st, left = _status(day, today)
                if str(check.status.value) == "received":
                    st, left = "done", None
                elif str(check.status.value) == "partial":
                    st = "partial"
                rows.append(
                    {
                        "kind": kind,
                        "label": label,
                        "date": day.isoformat(),
                        "status": st,
                        "days_left": left,
                        "is_explicit": True,
                        "basis": {
                            "type": "refund_check",
                            "clause_id": None,
                            "clause_title": None,
                            "quote": f"사용자가 기록한 환불 예정일 {day.isoformat()}",
                            "derivation": f"환불 확인 기록(상태: {check.status.value})",
                        },
                        "action": ACTION_HINT[kind],
                        "case_id": check.case_id,
                    }
                )
            else:
                rows.append(
                    {
                        "kind": kind,
                        "label": label,
                        "date": None,
                        "status": "unconfirmed",
                        "days_left": None,
                        "is_explicit": False,
                        "basis": {
                            "type": "none",
                            "clause_id": None,
                            "clause_title": None,
                            "quote": None,
                            "derivation": None,
                        },
                        "action": ACTION_HINT[kind],
                        "reason": "환불 예정일이 아직 기록되지 않았어요"
                        " — 가게 답변을 받으면 적어 주세요",
                    }
                )
            continue

        matched = _matching_clauses(clauses, keywords)
        row: dict[str, Any] | None = None
        for c in matched:
            text = _norm(c.get("text") or "")
            day, derivation = _parse_explicit(text, expiry, p.contract.signed_on)
            if day is not None:
                row = {
                    "kind": kind,
                    "label": label,
                    "date": day.isoformat(),
                    "is_explicit": True,
                    "basis": {
                        "type": "contract_clause",
                        "clause_id": c.get("clause_id"),
                        "clause_title": c.get("title"),
                        "quote": text[:500],
                        "derivation": derivation,
                    },
                    "action": ACTION_HINT[kind],
                }
                break
            if derivation == "cannot_anchor" and row is None:
                row = {
                    "kind": kind,
                    "label": label,
                    "date": None,
                    "status": "unconfirmed",
                    "days_left": None,
                    "is_explicit": False,
                    "basis": {
                        "type": "contract_clause",
                        "clause_id": c.get("clause_id"),
                        "clause_title": c.get("title"),
                        "quote": text[:500],
                        "derivation": None,
                    },
                    "action": ACTION_HINT[kind],
                    "reason": "기준이 되는 날짜(결제일 등)가 계약서·기록에 없어"
                    " 계산하지 않았어요 — 추측하지 않아요",
                }
        if row is not None:
            if row["date"] is not None:
                st, left = _status(date.fromisoformat(row["date"]), today)
                row["status"], row["days_left"] = st, left
            rows.append(row)
            continue
        if matched:
            c = matched[0]
            text = _norm(c.get("text") or "")
            rows.append(
                {
                    "kind": kind,
                    "label": label,
                    "date": None,
                    "status": "unconfirmed",
                    "days_left": None,
                    "is_explicit": False,
                    "basis": {
                        "type": "contract_clause",
                        "clause_id": c.get("clause_id"),
                        "clause_title": c.get("title"),
                        "quote": text[:500],
                        "derivation": None,
                    },
                    "action": ACTION_HINT[kind],
                    "reason": "조항은 있지만 기한 날짜·기간이 명시되지 않아"
                    " 계산하지 않았어요 — 추측하지 않아요",
                }
            )
        else:
            rows.append(
                {
                    "kind": kind,
                    "label": label,
                    "date": None,
                    "status": "unconfirmed",
                    "days_left": None,
                    "is_explicit": False,
                    "basis": {
                        "type": "none",
                        "clause_id": None,
                        "clause_title": None,
                        "quote": None,
                        "derivation": None,
                    },
                    "action": ACTION_HINT[kind],
                    "reason": "계약서에 이 기한이 적혀 있지 않아요 — 추측하지 않고 미확인으로 둬요",
                }
            )
    rows.sort(key=lambda r: (r["date"] is None, r["date"] or "9999-12-31", r["kind"]))
    return rows


def _notifications_for_pass(store, pass_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for doc_id, _v, body in store.list_docs("notification"):
        target = body.get("target") or {}
        if target.get("pass_id") == pass_id:
            out.append(
                {
                    "notification_id": body.get("notification_id") or doc_id,
                    "code": body.get("code"),
                    "title": body.get("title"),
                    "created_at": body.get("created_at"),
                }
            )
    return out


def _events_for_pass(store, pass_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for doc_id, _v, body in store.list_docs("events"):
        ref = body.get("ref") or {}
        if ref.get("ref_id") == pass_id:
            out.append(
                {
                    "event_id": body.get("event_id") or doc_id,
                    "kind": body.get("kind"),
                    "source_ref": body.get("source_ref"),
                    "occurred_at": body.get("occurred_at"),
                }
            )
    return out


def impact(
    store, pass_id: str, *, new_expires_on: date | None = None, as_of: date | None = None
) -> dict[str, Any]:
    """기한(만료일)을 바꿨을 때 목표·알림·요청서에 생기는 영향을 미리 계산한다.

    저장은 하지 않는다.
    """
    from app.tasks import lifecycle as lc

    p = store.get_pass(pass_id)
    if p is None:
        raise KeyError(pass_id)
    today = as_of or kst_now().astimezone(KST).date()
    old = compute_deadlines(store, p, as_of=today)
    new = compute_deadlines(store, p, as_of=today, expiry_override=new_expires_on)
    old_by = {r["kind"]: r for r in old}
    new_by = {r["kind"]: r for r in new}
    changes = [
        {
            "kind": k,
            "label": old_by[k]["label"],
            "before_date": old_by[k]["date"],
            "after_date": new_by[k]["date"],
            "changed": old_by[k]["date"] != new_by[k]["date"],
        }
        for k in old_by
        if k in new_by
    ]

    # 만료일이 없는 이용권(None)도 미리보기가 돼야 한다
    old_expires = p.contract.expires_on.isoformat() if p.contract.expires_on else None
    goals = []
    for g in lc.list_goals(store):
        if g.get("pass_id") != pass_id or g["status"] in ("completed", "cancelled"):
            continue
        next_check = g.get("next_check_on")
        goals.append(
            {
                "goal_id": g["goal_id"],
                "status": g["status"],
                "next_check_on": next_check,
                "affected": bool(next_check and next_check == old_expires),
                "note": (
                    "다음 확인일이 옛 만료일과 같아 새 날짜로 다시 계산해야 해요"
                    if next_check and next_check == old_expires
                    else "다음 확인일은 환불 예정일 등 다른 날짜 기준이라 그대로예요"
                ),
            }
        )

    drafts = []
    for c in store.list_cases(pass_id):
        for d in store.drafts_of(c):
            if d.status.value == "pending_approval":
                drafts.append(
                    {
                        "draft_id": d.draft_id,
                        "case_id": c.case_id,
                        "route": d.route.value,
                        "status": d.status.value,
                        "needs_reapproval": True,
                        "note": "계약 버전이 올라가면 승인 직전 다시 확인에서"
                        " 무효(409 stale)가 될 수 있어요",
                    }
                )

    from app.personal import service as personal

    pref = personal.get_pass_preference(store, pass_id)
    offsets = (
        [0, int(pref["reminder_days"])]
        if pref.get("confirmed_at")
        and pref.get("reminder_enabled")
        and pref.get("reminder_days") is not None
        else ([] if pref.get("reminder_enabled") is False else [7, 3, 0])
    )
    if not pref.get("confirmed_at"):
        offsets = [7, 3, 0]

    def schedule(day: date | None) -> list[dict[str, Any]]:
        if day is None:
            return []
        return [
            {
                "offset_days": n,
                "on": (day - timedelta(days=n)).isoformat(),
                "code": "N10" if n == 0 else "N09",
            }
            for n in sorted(set(offsets), reverse=True)
        ]

    return {
        "pass_id": pass_id,
        "as_of": today.isoformat(),
        "change": {
            "field": "contract.expires_on",
            "before": p.contract.expires_on.isoformat() if p.contract.expires_on else None,
            "after": new_expires_on.isoformat() if new_expires_on else None,
            "saved": False,
        },
        "deadlines": changes,
        "goals": goals,
        "drafts": drafts,
        "notifications": {
            "stored": _notifications_for_pass(store, pass_id),
            "payment_reminder_schedule_before": schedule(p.contract.expires_on),
            "payment_reminder_schedule_after": schedule(new_expires_on),
            "note": "만료 알림은 스케줄러 tick이 저장된 만료일과"
            " 알림 설정(7·3·0일 전 기본)으로 다시 계산해요",
        },
        "events": _events_for_pass(store, pass_id),
        "note": "미리보기일 뿐 저장하지 않아요."
        " 실제로 바꾸려면 기존 PATCH /api/passes/{id}를 써 주세요",
    }


def deadlines_for(store, pass_id: str, *, as_of: date | None = None) -> dict[str, Any]:
    p = store.get_pass(pass_id)
    if p is None:
        raise KeyError(pass_id)
    today = as_of or kst_now().astimezone(KST).date()
    rows = compute_deadlines(store, p, as_of=today)
    return {
        "pass_id": pass_id,
        "as_of": today.isoformat(),
        "business": {"name": p.business.name, "branch": p.business.branch},
        "product_name": p.contract.product_name,
        "deadlines": rows,
        "confirmed_count": sum(1 for r in rows if r["date"] is not None),
        "unconfirmed_count": sum(1 for r in rows if r["date"] is None),
        "note": "계약서에 명시된 날짜·기간만 계산해요."
        " 명시되지 않은 기한은 추측하지 않고 '미확인'으로 둬요.",
    }
