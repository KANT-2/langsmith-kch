from datetime import date
from pathlib import Path

from app.graph.personal_step import build_input, deterministic_plan
from app.schemas import NoticeType, Pass

NOTICE = "A필라테스 연남점입니다. 다음 달부터 새 운영사가 회원 이용권을 승계합니다."


def compare():
    p = Pass.model_validate_json(
        Path(__file__).with_name("sample_pass.json").read_text(encoding="utf8")
    )
    rows = []
    for left, official, goal, confirmed in [
        (32, True, "continue_using", True),
        (32, True, "want_to_end", True),
        (32, True, "want_to_end", False),
        (32, False, "want_to_end", True),
        (0, True, "want_to_end", True),
    ]:
        inp = build_input(
            p=p,
            notice_body=NOTICE,
            notice_type=NoticeType.TRANSFER,
            remaining_sessions=left,
            impact_confirmed=left > 0,
            correction=False,
            previous_artifact=False,
            verified_source=official,
            context={"preference": {"goal": goal, "confirmed": confirmed}},
        )
        plan = deterministic_plan(inp, NoticeType.TRANSFER)
        rows.append(
            dict(
                left=left,
                official=official,
                goal=inp.goal,
                decision=plan["decision"],
                reason=plan["reason"],
                route=plan.get("recommendation"),
            )
        )
    return {"notice": NOTICE, "rows": rows}


def report(g):
    steps = g["steps"]
    calls = [
        a for s in steps for a in s["evidence"] if isinstance(a, dict) and "tool" in a and "ok" in a
    ]
    return dict(
        completed=sum(s["status"] == "done" for s in steps),
        skipped=sum(s["status"] == "skipped" for s in steps),
        calls=len(calls),
        success=sum(a["ok"] is True for a in calls),
        replans=len(g["replan_reasons"]),
        failures=sum(s["status"] == "failed" for s in steps),
    )


def priority(g, today: date):
    due = g.get("next_check_on")
    if g["status"] in {"paused", "cancelled", "completed"}:
        return (4, "")
    if due and due <= today.isoformat():
        return (0, due)
    if g["needs_approval"]:
        return (1, due or "9999")
    if g["status"] == "on_hold":
        return (2, "")
    return (3, due or "9999")


def cross_priorities(store, today: date) -> list[dict]:
    """N05 여러 사건 우선순위: 이용권 목표·차용 목표·목표 없는 ACTION 사건을 한 줄로 정렬.

    순서: 기한 지남 → 승인 필요 → 확인 필요(보류) → 기한 가까운 순 → 걸린 금액 큰 순.
    확인된 '기한 중요' 목표는 같은 단계 안에서 앞으로.
    점수로 숨기지 않고 모든 항목을 이유와 함께 보여 준다.
    """
    from app.tasks import lifecycle as lc
    from app.tasks import loan_goal as lg
    from app.verify.money import summarize

    items: list[dict] = []
    goal_cases: set[str] = set()
    for g in lc.list_goals(store):
        goal_cases.update(g.get("case_ids", []))
        if g["status"] in ("completed", "cancelled"):
            continue
        p = store.get_pass(g.get("pass_id")) if g.get("pass_id") else None
        amount = summarize(p).unused_value if p is not None else None
        items.append(
            {
                "kind": "pass_goal",
                "id": g["goal_id"],
                "title": g.get("title") or "선결제 이용권 환불 끝까지 챙기기",
                "href": f"/goals/{g['goal_id']}",
                "action_label": {
                    "waiting_approval": "요청서 검토하고 승인하기",
                    "on_hold": "확인할 정보 확인하기",
                    "paused": "다시 이어 가기",
                    "partial": "남은 환불 확인하기",
                }.get(g["status"], "맡긴 일 확인하기"),
                "status": g["status"],
                "due": g.get("next_check_on"),
                "amount": amount,
                "needs_approval": g["status"] == "waiting_approval",
                "needs_user_confirmation": g["status"] in ("waiting_approval", "on_hold"),
                "deadline_matters": False,
            }
        )
    for g in lg.list_all(store):
        if g["status"] in ("completed", "cancelled"):
            continue
        obs = g.get("observed") or {}
        items.append(
            {
                "kind": "loan_goal",
                "id": g["goal_id"],
                "title": g.get("title") or "빌려준 돈 끝까지 받기",
                "href": f"/loans/{g['loan_id']}" if g.get("loan_id") else None,
                "action_label": {
                    "on_hold": "약속 조건 확인하기",
                    "partial": "상환 기록 확인하기",
                }.get(g["status"], "맡긴 일 확인하기"),
                "status": g["status"],
                "due": g.get("next_check_on"),
                "amount": obs.get("balance"),
                "needs_approval": False,
                "needs_user_confirmation": g["status"] == "on_hold",
                "deadline_matters": obs.get("goal") == "deadline_matters",
            }
        )
    for c in store.list_cases():
        if (
            c.decision.value == "ACTION"
            and c.case_id not in goal_cases
            and store.successor_case(c.case_id) is None
        ):
            p = store.get_pass(c.pass_id)
            needs_approval = any(d.status.value == "pending_approval" for d in store.drafts_of(c))
            items.append(
                {
                    "kind": "case",
                    "id": c.case_id,
                    "title": c.summary,
                    "href": f"/cases/{c.case_id}",
                    "action_label": (
                        "요청서 검토하고 승인하기" if needs_approval else "확인 결과 보기"
                    ),
                    "status": "action_open",
                    "due": None,
                    "amount": summarize(p).unused_value if p is not None else None,
                    "needs_approval": needs_approval,
                    "needs_user_confirmation": needs_approval,
                    "deadline_matters": False,
                }
            )
    t = today.isoformat()

    def key(x):
        overdue = bool(x["due"] and x["due"] <= t)
        bucket = (
            0 if overdue else 1 if x["needs_approval"] else 2 if x["status"] == "on_hold" else 3
        )
        return (
            bucket,
            0 if x["deadline_matters"] else 1,
            x["due"] or "9999-12-31",
            -(x["amount"] or 0),
        )

    out = []
    for rank, x in enumerate(sorted(items, key=key), 1):
        why = []
        if x["due"] and x["due"] <= t:
            why.append("확인할 날이 지났어요")
        elif x["due"]:
            why.append(f"다음 확인 {x['due']}")
        if x["needs_approval"]:
            why.append("승인이 필요해요")
        if x["status"] == "on_hold":
            why.append("확인할 정보가 있어요")
        if x["deadline_matters"]:
            why.append("기한이 중요하다고 고르셨어요")
        if x["amount"]:
            why.append(f"걸린 금액 {x['amount']:,}원")
        out.append({**x, "rank": rank, "why": why})
    return out
