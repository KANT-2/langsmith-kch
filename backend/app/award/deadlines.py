"""P0-03 실행 가능한 마지막 날짜 (#101 호환 어댑터).

판단(조항 분류·날짜 있는 조항에서의 기한 계산)은 v15.contract_ops(단일 규칙)가 한다.
이 모듈은 그 결과를 #101 화면 계약(8종 기한·상태·명시 여부·근거)으로 변환한다.

- v15.contract_ops.action_deadlines: 만료일 기준 "N일 전"·조항의 실제 날짜(절대 날짜·월일)
- #101 계약은 만료일 기준 조항만 확정한다. 결제일·청구일 기준 조항은 결제일을 만료일로
  바꿔 추측하지 않고 '미확인'으로 둔다 (v15 예방 계획은 다음 청구일을 계약의 실제 날짜로 사용)
- 환불 후속 확인일은 환불 확인 기록(refund_check)의 사용자 기록 예정일만 쓴다
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as kst_now
from app.v15 import contract_ops as cops

# (종류, 화면 이름, v15 조항 카테고리)
DEADLINE_TOPICS: list[tuple[str, str, str]] = [
    ("refund_request", "환불 요청 마감일", "refund"),
    ("refund_followup", "환불 후속 확인일", ""),
    ("pause_apply", "휴회 신청 마감일", "pause"),
    ("transfer_apply", "양도 신청 마감일", "transfer"),
    ("extension_apply", "연장 신청 기한", "extension"),
    ("cancellation", "계약 해지 신청 기한", "termination"),
    ("auto_debit_cancel", "자동결제 해지 가능 기한", "auto_payment"),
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


def _clause_rows(store, p) -> list[dict[str, Any]]:
    """OCR로 보존한 계약 조항 (v15 계약 분석과 같은 원문)."""
    return list(cops._pass_clauses(store, p))


def _active_check(store, pass_id: str):
    from app.passes import refund_check as rc

    checks = [c for c in rc.list_checks(store) if c.pass_id == pass_id]
    checks = [c for c in checks if str(c.status.value) != "superseded"]
    if not checks:
        return None
    checks.sort(key=lambda c: str(c.updated_at), reverse=True)
    return checks[0]


def _quote_by_clause(
    clauses: list[dict[str, Any]], clause_id: Any
) -> tuple[str | None, str | None]:
    for c in clauses:
        if c.get("clause_id") == clause_id:
            text = " ".join(str(c.get("text") or "").split())
            return text[:500], str(c.get("title") or "")
    return None, None


def _unconfirmed(
    kind: str,
    label: str,
    *,
    clause_id: Any = None,
    clause_title: str | None = None,
    quote: str | None = None,
    reason: str,
    basis_type: str = "contract_clause",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "label": label,
        "date": None,
        "status": "unconfirmed",
        "days_left": None,
        "is_explicit": False,
        "basis": {
            "type": basis_type,
            "clause_id": clause_id,
            "clause_title": clause_title,
            "quote": quote,
            "derivation": None,
        },
        "action": ACTION_HINT[kind],
        "reason": reason,
    }


def compute_deadlines(
    store, p, *, as_of: date | None = None, expiry_override: date | None = None
) -> list[dict[str, Any]]:
    """이용권 하나의 행동 마감일 목록. v15.contract_ops 단일 규칙 위의 #101 어댑터."""
    today = as_of or kst_now().astimezone(KST).date()
    clauses = _clause_rows(store, p)
    analyzed = cops.analyze_clauses(clauses)
    grouped = cops.clauses_by_category(analyzed)

    # v15 단일 규칙: 만료일을 바꿔 미리보기 할 때는 만료일만 바꾼 사본으로 계산한다
    target = p
    if expiry_override is not None:
        target = p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": expiry_override})}
        )
    canonical = cops.action_deadlines(target, analyzed, today)
    cl_deadlines = [d for d in canonical if d.get("kind") == "clause_deadline"]

    rows: list[dict[str, Any]] = []
    expiry = target.contract.expires_on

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
            _unconfirmed(
                "pass_expiry",
                "이용권 만료일",
                reason="계약서에 유효기간(만료일)이 적혀 있지 않아 확인할 수 없어요"
                " — 추측하지 않아요",
                basis_type="none",
            )
        )

    # 2) 환불 후속 확인일 — 환불 확인 기록(H9)의 사용자 기록 예정일만
    check = _active_check(store, p.pass_id)
    for kind, label, category in DEADLINE_TOPICS:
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
                    _unconfirmed(
                        kind,
                        label,
                        reason="환불 예정일이 아직 기록되지 않았어요"
                        " — 가게 답변을 받으면 적어 주세요",
                        basis_type="none",
                    )
                )
            continue

        # 3) 나머지 기한 — v15 조항 분석(카테고리)의 첫 해당 마감일을 쓴다
        matched = grouped.get(category, [])
        hit = next((d for d in cl_deadlines if category in (d.get("categories") or [])), None)
        if hit is None:
            if matched:
                c0 = matched[0]
                quote, title = _quote_by_clause(clauses, c0.get("clause_id"))
                rows.append(
                    _unconfirmed(
                        kind,
                        label,
                        clause_id=c0.get("clause_id"),
                        clause_title=title,
                        quote=quote,
                        reason="조항은 있지만 기한 날짜·기간이 명시되지 않아"
                        " 계산하지 않았어요 — 추측하지 않아요",
                    )
                )
            else:
                rows.append(
                    _unconfirmed(
                        kind,
                        label,
                        reason="계약서에 이 기한이 적혀 있지 않아요"
                        " — 추측하지 않고 미확인으로 둬요",
                        basis_type="none",
                    )
                )
            continue

        quote, title = _quote_by_clause(clauses, hit.get("clause_id"))
        reference = hit.get("reference")
        # #101 계약: 결제일·청구일 기준 조항은 만료일로 바꿔 추측하지 않는다
        billing_anchored = reference == "next_billing_on" and hit.get("computed")
        if billing_anchored:
            rows.append(
                _unconfirmed(
                    kind,
                    label,
                    clause_id=hit.get("clause_id"),
                    clause_title=title,
                    quote=quote,
                    reason="기준이 되는 날짜(결제일 등)가 계약서·기록에 없어"
                    " 계산하지 않았어요 — 추측하지 않아요",
                )
            )
            continue
        if hit.get("computed") and hit.get("date"):
            day = date.fromisoformat(hit["date"])
            st, left = _status(day, today)
            derivation = hit.get("derivation") or hit.get("basis")
            rows.append(
                {
                    "kind": kind,
                    "label": label,
                    "date": hit["date"],
                    "status": st,
                    "days_left": left,
                    "is_explicit": True,
                    "basis": {
                        "type": "contract_clause",
                        "clause_id": hit.get("clause_id"),
                        "clause_title": title,
                        "quote": quote or hit.get("basis_quote"),
                        "derivation": derivation,
                    },
                    "action": ACTION_HINT[kind],
                }
            )
            continue
        rows.append(
            _unconfirmed(
                kind,
                label,
                clause_id=hit.get("clause_id"),
                clause_title=title,
                quote=quote or hit.get("basis_quote"),
                reason=hit.get("reason") or "날짜를 확인하지 못했어요 — 추측하지 않아요",
            )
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
