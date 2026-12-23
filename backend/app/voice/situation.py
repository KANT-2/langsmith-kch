"""지금 상황 정리: 대화가 목록을 읽지 않고 '무엇이 급한지 → 왜 → 다음에 할 일'로 답하게 하는 자료.

- 순서는 홈 화면과 같은 계산(``tasks.insights.cross_priorities``)을 따른다. 모델이 정하지 않는다.
- 금액·날짜는 저장된 값과 ``verify.money.summarize``만 쓴다. 모르는 값은 넣지 않는다.
- 받을 금액이나 법적 결과를 약속하는 말은 만들지 않는다. 읽기 전용이다.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.loans import service as loans
from app.passes import registration as reg
from app.verify.money import summarize

SOON_DAYS = 7
MAX_ITEMS = 4


def _won(n: int) -> str:
    """32만 원 · 233,333원. 만 원으로 떨어지면 말하기 쉬운 모양으로."""
    return f"{n // 10000:,}만 원" if n and n % 10000 == 0 else f"{n:,}원"


def _day(d: date | None, today: date) -> str:
    if d is None:
        return ""
    gap = (d - today).days
    near = {0: "오늘", 1: "내일", 2: "모레"}.get(gap)
    label = f"{d.month}월 {d.day}일"
    if near:
        return f"{near}({label})"
    return f"{label}({-gap}일 지남)" if gap < 0 else f"{label}({gap}일 뒤)"


def _billing(p: Any, money: Any, today: date) -> str:
    """이번에 청구될 돈과 남은 전체를 섞어 말하지 않도록 나눠 적는다."""
    inst = p.payment.installment
    left = inst.months - inst.paid_count if inst else 0
    if left <= 0 or money.next_billing_on is None:
        return ""
    each = round(money.remaining_installment_principal / left)
    about = "" if left == 1 else "약 "
    return (
        f"{_day(money.next_billing_on, today)}에 이번 달 할부 원금 {about}{_won(each)}이 청구돼요"
    )


def _iga(word: str) -> str:
    code = ord(word[-1]) - 0xAC00 if word else -1
    if not 0 <= code <= 11171:
        return f"{word}이(가)"
    return word + ("이" if code % 28 else "가")


def _name(p: Any) -> str:
    return " ".join(x for x in (p.business.name, p.business.branch) if x)


def _case_item(store, case: Any, today: date, now: datetime) -> dict[str, Any] | None:
    """요청서가 승인을 기다리는 사건, 또는 환불을 기다리는 사건."""
    from app.approval.service import approval_expired
    from app.passes import refund_check

    p = store.get_pass(case.pass_id)
    if p is None or p.is_settled():
        return None
    name, money = _name(p), summarize(p)
    kind = str(case.classification.notice_type.value) if case.classification else ""
    closing = kind == "closure"
    pending = [d for d in store.drafts_of(case) if d.status.value == "pending_approval"]
    check = next((c for c in refund_check.list_checks(store) if c.case_id == case.case_id), None)

    if pending:
        why = []
        if money.unused_value:
            why.append(
                f"안 쓴 수업이 {money.remaining_sessions}회, "
                f"단순 계산으로 {_won(money.unused_value)}어치 남아 있어요"
            )
        if money.remaining_installment_principal:
            if bill := _billing(p, money, today):
                why.append(bill)
            why.append(f"남은 할부는 모두 합쳐 {_won(money.remaining_installment_principal)}이에요")
        blanks = list(dict.fromkeys(m for d in pending for m in d.missing_info))
        if any(approval_expired(d, now) for d in pending):
            step = "요청서를 만든 지 하루가 지나서, 다시 확인한 뒤 승인할 수 있어요"
        elif blanks:
            step = f"요청서 화면에서 {', '.join(blanks[:3])}만 채우면 승인할 수 있어요"
        else:
            step = "요청서 화면에서 읽어 보고 맞으면 승인해 주세요"
        return {
            "what": f"{_iga(name)} 문을 닫아요. 요청서 {len(pending)}건을 준비해 뒀어요"
            if closing
            else f"{name} 요청서 {len(pending)}건이 승인을 기다려요",
            "why": why,
            "next_step": step,
            "urgency": "now",
        }
    if check is not None and check.status.value not in ("received", "superseded"):
        got, left = check.received_amount, check.remaining_amount
        due = check.next_check_on or check.expected_refund_on
        late = due < today
        if got and left:
            what = f"{name}에서 받을 돈이 {_won(left)} 남았어요"
            why = [f"{_won(got)}은 이미 들어왔어요"]
        else:
            what = f"{name} 환불을 아직 기다리고 있어요"
            why = [f"예상한 금액은 {_won(left)}이에요"] if left else []
        why.append(
            f"약속한 날이 {_day(due, today)}이에요"
            if late
            else f"다음 확인일은 {_day(due, today)}이에요"
        )
        return {
            "what": what,
            "why": why,
            "next_step": "들어온 돈이 있는지 확인하고 알려 주세요"
            if late
            else "그날까지 따로 할 일은 없어요. 돈이 들어오면 알려 주세요",
            "urgency": "now" if late else "waiting",
        }
    return None


def build(store, now: datetime, limit: int = MAX_ITEMS) -> list[dict[str, Any]]:
    """급한 순서대로 정리한 일. 첫 번째가 지금 가장 먼저 볼 일이다."""
    from app.tasks import lifecycle as lc
    from app.tasks.insights import cross_priorities

    today = now.date()
    urgent: list[dict[str, Any]] = []
    waiting: list[dict[str, Any]] = []
    seen_passes: set[str] = set()
    checked: set[str] = set()
    goals = {g["goal_id"]: g for g in lc.list_goals(store)}
    cases = {c.case_id: c for c in store.list_cases()}

    for pr in cross_priorities(store, today):
        if pr["kind"] == "loan_goal":
            continue  # 차용은 아래에서 기한과 잔액으로 한 번만 말한다
        ids = [pr["id"]] if pr["kind"] == "case" else goals.get(pr["id"], {}).get("case_ids", [])
        case = next((cases[i] for i in reversed(ids) if i in cases), None)
        if case is None or case.pass_id in seen_passes:
            continue
        item = _case_item(store, case, today, now)
        if item is None:
            continue
        seen_passes.add(case.pass_id)
        (urgent if item["urgency"] == "now" else waiting).append(item)

    for case in cases.values():  # 최근 것이 먼저. 이용권마다 마지막 판단만 본다
        if case.pass_id in seen_passes:
            continue
        seen_cases = case.pass_id in checked
        checked.add(case.pass_id)
        fresh = (now - case.created_at).days <= SOON_DAYS
        p = store.get_pass(case.pass_id)
        if seen_cases or not fresh or p is None or case.decision.value != "HOLD":
            continue
        urgent.append(
            {
                "what": f"{_name(p)} 소식은 아직 확실하지 않아요",
                "why": [case.summary.rstrip(".")],
                "next_step": "센터에서 받은 공식 공지가 있으면 소식 넣기에 넣어 주세요",
            }
        )

    dated: list[tuple[date, dict[str, Any]]] = []
    for loan in loans.list_loans(store):
        left = loans.balance(loan)
        if str(loan.status.value) != "active" or loan.due_on is None or not left:
            continue
        gap = (loan.due_on - today).days
        if gap > SOON_DAYS:
            continue
        lent = loan.role.value == "lender"
        who = loan.counterparty_ref or "상대"
        item = {
            "what": f"{who}에게 {'받을' if lent else '갚을'} 돈 {_won(left)}이 남았어요",
            "why": [f"약속한 날은 {_day(loan.due_on, today)}이에요"],
            "next_step": (
                "받았는지 확인하고 기록해 주세요" if lent else "보낼 돈을 미리 확인해 주세요"
            ),
        }
        if gap < 0:
            urgent.append(item)
        else:
            dated.append((loan.due_on, item))
    for p in store.list_passes():
        if p.is_settled() or p.pass_id in seen_passes:
            continue
        m = summarize(p)
        if m.next_billing_on and m.remaining_installment_principal:
            if 0 <= (m.next_billing_on - today).days <= SOON_DAYS:
                dated.append((m.next_billing_on, {
                    "what": f"{_name(p)} 할부가 있어요. {_billing(p, m, today)}",
                    "why": [f"남은 할부는 모두 {_won(m.remaining_installment_principal)}이에요"],
                    "next_step": "센터에 문제가 없으면 따로 할 일은 없어요",
                }))  # fmt: skip
        left, end = reg.remaining_sessions(p), p.contract.expires_on
        if end and left and 0 <= (end - today).days <= SOON_DAYS:
            dated.append((end, {
                "what": f"{_name(p)} 이용권이 {_day(end, today)}에 끝나요",
                "why": [f"아직 {left}회 남았어요"],
                "next_step": "그 전에 예약하거나 연장할 수 있는지 센터에 물어보세요",
            }))  # fmt: skip

    soon = [it for _, it in sorted(dated, key=lambda x: x[0])]
    rows = [{**it, "urgency": "now"} for it in urgent]
    rows += [{**it, "urgency": "soon"} for it in soon]
    rows += [{**it, "urgency": "waiting"} for it in waiting]
    return [{"rank": i, **it} for i, it in enumerate(rows[:limit], 1)]


def say(items: list[dict[str, Any]]) -> str:
    """모델 없이도 같은 순서로 말한다: 가장 급한 일 → 이유 → 다음 행동 → 그다음 일 하나."""
    if not items:
        return "지금 급하게 챙길 일은 없어요."
    top = items[0]
    opening = {
        "now": "지금 가장 먼저 볼 일이 있어요.",
        "soon": "당장 급한 일은 없고, 곧 챙길 일이 있어요.",
        "waiting": "지금 당장 하실 일은 없어요.",
    }[top["urgency"]]
    parts = [opening, f"{top['what']}.", *(f"{w}." for w in top["why"][:3]), f"{top['next_step']}."]
    if len(items) > 1:
        parts.append(f"그다음은, {items[1]['what']}.")
    return " ".join(parts)
