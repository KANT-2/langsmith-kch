"""LangGraph integration surface; the host owns verified facts and persistence."""

from typing import TypedDict

from .personal_policy import evaluate, precheck


class State(TypedDict, total=False):
    facts: dict
    plan: dict | None


def build_personal_graph():
    from langgraph.graph import END, START, StateGraph

    def gate(state: State):
        blocked = precheck(state["facts"])
        return {"plan": blocked.as_dict() if blocked else None}

    def decide(state: State):
        return {"plan": evaluate(state["facts"]).as_dict()}

    def branch(state: State):
        return "done" if state.get("plan") is not None else "decide"

    graph = StateGraph(State)
    graph.add_node("precheck", gate)
    graph.add_node("personal_check", decide)
    graph.add_edge(START, "precheck")
    graph.add_conditional_edges("precheck", branch, {"done": END, "decide": "personal_check"})
    graph.add_edge("personal_check", END)
    return graph.compile()


class NoticeState(TypedDict, total=False):
    text: str
    verified: dict
    goal: str | None
    goal_confirmed: bool
    candidate: dict
    unresolved_legal_question: bool
    citations: list
    as_of: str | None
    classifier_usage: dict
    retrieval_usage: dict
    agreement_type: str | None
    previous_artifact: bool
    grounding: dict
    plan: dict | None


def build_notice_graph(model, *, budget=None, search=None, citation_selector=None, judge=None):
    """Run verified precheck -> classifier -> Personal plan, without side effects.

    The host supplies authenticated, independently verified context. The model
    receives only the selected message; it cannot supply or modify that context.
    Model failures propagate as execution errors, not fabricated decisions.

    The classifier never calls the provider unbounded: without ``budget`` each run
    gets a fresh default ``ExecutionBudget`` (12 calls, 20,000 tokens, 90 s), and a
    model that cannot carry those limits fails closed. Search and grounding still
    need an explicit budget, shared with ``run_notice_graph`` for the run deadline.
    """
    from langgraph.graph import END, START, StateGraph

    from .personal_classifier import Candidate, classify_with_retry, negates_event
    from .personal_notice import evaluate_notice_candidate, precheck_notice

    def gate(state: NoticeState):
        blocked = precheck_notice(**state["verified"])
        return {"plan": blocked.as_dict() if blocked else None, "candidate": {}}

    def classify(state: NoticeState):
        from .personal_budget import ExecutionBudget

        # Every model call is bounded; usage (include_raw) is always collected.
        run_budget = budget if budget is not None else ExecutionBudget()
        usage = {}
        candidate = classify_with_retry(state["text"], model, budget=run_budget, usage=usage)
        return {"candidate": candidate.model_dump(), "classifier_usage": usage or {}}

    def decide(state: NoticeState):
        plan = evaluate_notice_candidate(
            Candidate.model_validate(state["candidate"]),
            goal=state.get("goal"),
            goal_confirmed=state.get("goal_confirmed") is True,
            event_in_doubt=negates_event(state["text"]),
            previous_artifact=state.get("previous_artifact") is True,
            **state["verified"],
        )
        return {"plan": plan.as_dict()}

    def ground(state: NoticeState):
        from datetime import date

        from .personal_grounding import check_grounding
        from .personal_policy import Plan
        from .personal_retrieval import (
            metered_call,
            retrieve_for_plan,
            search_required,
        )

        def hold(message):
            plan = Plan("HOLD", "evidence_conflict", (message,)).as_dict()
            return {"plan": plan, "citations": []}

        plan = Plan(**state["plan"])
        required = state.get("unresolved_legal_question") is True
        if not search_required(plan, unresolved_legal_question=required):
            return {"citations": []}
        if search is None or citation_selector is None or budget is None:
            return hold("검색 근거를 확인해 주세요.")
        try:
            as_of = date.fromisoformat(state.get("as_of") or "")
        except (TypeError, ValueError):
            # Without a decision date, effective dates cannot be checked: never ground.
            return hold("판단 기준 날짜를 확인해 주세요.")
        # Only a generic category is sent to retrieval.
        try:
            evidence, search_usage = retrieve_for_plan(
                plan, state["candidate"]["category"], search, budget, unresolved_legal_question=True
            )
            context = (
                {
                    "reason": plan.reason,
                    "as_of": as_of,
                    "agreement_type": state.get("agreement_type"),
                }
                if getattr(citation_selector, "wants_context", False)
                else {}
            )
            citations, select_usage = metered_call(citation_selector, budget, evidence, **context)
            citations = list(citations)
        except TimeoutError:
            raise
        except Exception:
            # Search outage or malformed results never become an answer without grounds.
            return hold("검색에 실패했어요. 근거를 다시 확인해 주세요.")
        verdict = check_grounding(
            plan.reason,
            citations,
            evidence,
            as_of=as_of,
            agreement_type=state.get("agreement_type") or "",
            judge=(lambda **kw: metered_call(judge, budget, **kw)[0]) if judge else None,
        )
        grounding = {
            "ok": verdict.ok,
            "failures": list(verdict.failures),
            "supported": [list(x) for x in verdict.supported],
            "excluded": [list(x) for x in verdict.excluded],
            "mode": verdict.mode,
            "assurance": verdict.assurance,
        }
        usage = {"search": search_usage, "selector": select_usage}
        if not verdict.ok:
            out = hold("근거가 판단을 뒷받침하는지 다시 확인해 주세요.")
            return {**out, "grounding": grounding, "retrieval_usage": usage}
        return {
            "plan": plan.as_dict(),
            "citations": citations,
            "grounding": grounding,
            "retrieval_usage": usage,
        }

    graph = StateGraph(NoticeState)
    graph.add_node("precheck", gate)
    graph.add_node("classify", classify)
    graph.add_node("ground", ground)
    graph.add_node("personal_check", decide)
    graph.add_edge(START, "precheck")
    graph.add_conditional_edges(
        "precheck",
        lambda state: "done" if state["plan"] is not None else "classify",
        {"done": END, "classify": "classify"},
    )
    graph.add_edge("classify", "personal_check")
    graph.add_edge("personal_check", "ground")
    graph.add_edge("ground", END)
    return graph.compile()


def evaluate_deadline_graph(event, loan, profile, **kwargs):
    """Validated #19 event to LangGraph decision, with no shared-state writes."""
    from .personal_contract import deadline_facts

    facts = deadline_facts(event, loan, profile, **kwargs)
    return build_personal_graph().invoke({"facts": facts})["plan"]


def evaluate_repayment_graph(event, loan, confirmations, history, **context):
    """Apply history gate and S13 balance/confirmation guard in a single path."""
    from .personal_completion import evaluate_repayment_snapshot
    from .personal_history import derive_history_flags
    from .personal_policy import precheck

    if event.kind != "repayment" or event.agreement_id != loan.loan_id:
        raise ValueError("repayment scope mismatch")
    if event.owner_id != loan.owner_id or event.terms_version != loan.terms_version:
        raise ValueError("repayment snapshot mismatch")
    owner = context["authorized_owner_id"]
    facts = dict(
        owner_id=event.owner_id,
        authorized_owner_id=owner,
        agreement_id=event.agreement_id,
        kind="repayment",
        **derive_history_flags(event, history, authorized_owner_id=owner),
    )
    blocked = precheck(facts)
    return (blocked or evaluate_repayment_snapshot(loan, confirmations, **context)).as_dict()


FAILURE_HOLD = {
    "TimeoutError": "실행 한도(시간·호출·토큰)를 넘었어요. 다시 시도해 주세요.",
}


def run_notice_graph(graph, state, config=None, *, budget=None):
    """Host entry: only authorization errors propagate; any other failure becomes HOLD.

    Never returns ACTION on failure. ``failure`` names the exception class only,
    so traces and UI carry no provider message or user text. The whole run is held
    to the deadline of ``budget`` (the one the graph was built with), or of a fresh
    default budget (90 s) when none is given, not only each model call.
    """
    from .personal_budget import ExecutionBudget, run_with_deadline
    from .personal_policy import Plan

    if budget is None:
        budget = ExecutionBudget()
    try:
        result = run_with_deadline(budget, graph.invoke, state, config)
    except PermissionError:
        # Authorization is the caller's error to handle; everything else is execution.
        raise
    except Exception as exc:
        name = type(exc).__name__
        message = FAILURE_HOLD.get(name, "처리 중 문제가 생겼어요. 다시 확인해 주세요.")
        plan = Plan("HOLD", "execution_failed", (message,)).as_dict()
        return {"plan": plan, "citations": [], "failure": name}
    return {**result, "failure": None}
