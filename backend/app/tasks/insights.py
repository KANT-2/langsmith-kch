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
