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
    host_ordered_correction: bool
    grounding: dict
    plan: dict | None
    # Wave 2 / 02b: 서버가 확인해 넘긴 구조화 사실 (프로필·선호·확인된 기억만)
    profile: dict
    preference: dict
    memories: list
    structured_facts: dict


EVIDENCE_GATES = ("hold", "inform")
# S01 (PM 12/17): shown with the kept ACTION when grounding is not verified yet.
EVIDENCE_PENDING_LINE = "법적 근거를 확인하기 전에는 요청서를 만들지 않아요."
# Grounding failures that only mean "not enough verified support yet". Every other
# failure (contradicting evidence, invalid or injected quotes, judge rejection or
# error) keeps the fail-closed HOLD in every mode.
INSUFFICIENT_FAILURES = frozenset({"no_citations", "too_few_documents"})
INSUFFICIENT_PREFIXES = ("missing_support:", "evidence_not_annotated_for:", "not_applicable_to:")


def insufficient_only(failures) -> bool:
    """True when every grounding failure only says that support is missing."""

    def missing(failure):
        return failure in INSUFFICIENT_FAILURES or any(
            failure.startswith(p) and len(failure) > len(p) for p in INSUFFICIENT_PREFIXES
        )

    failures = tuple(failures)
    return bool(failures) and all(isinstance(f, str) and missing(f) for f in failures)


def single_source_only(failures, citations, evidence, as_of):
    """Rename ``quote_or_source_invalid`` to ``too_few_documents`` when every quote is
    exact and in force and only the independent-document minimum is missing."""
    from .personal_retrieval import verify_citations

    failures = list(failures)
    if "quote_or_source_invalid" not in failures:
        return failures
    pairs = [
        (entry[0], entry[1])
        for entry in citations or ()
        if isinstance(entry, (tuple, list)) and len(entry) == 3
    ]
    if pairs and verify_citations(pairs, evidence, minimum=1, as_of=as_of):
        return ["too_few_documents" if f == "quote_or_source_invalid" else f for f in failures]
    return failures


def build_notice_graph(
    model,
    *,
    budget=None,
    search=None,
    citation_selector=None,
    judge=None,
    evidence_gate="hold",
):
    """Run verified precheck -> classifier -> Personal plan, without side effects.

    The host supplies authenticated, independently verified context. The model
    receives only the selected message; it cannot supply or modify that context.
    Model failures propagate as execution errors, not fabricated decisions.

    The classifier never calls the provider unbounded: without ``budget`` each run
    gets a fresh default ``ExecutionBudget`` (12 calls, 20,000 tokens, 90 s), and a
    model that cannot carry those limits fails closed. Search and grounding still
    need an explicit budget, shared with ``run_notice_graph`` for the run deadline.

    ``evidence_gate`` (S01, PM decision 12/17):
    - ``"hold"`` (default, unchanged): a grounding-required ACTION without verified
      grounding becomes HOLD ``evidence_conflict``.
    - ``"inform"``: when no search is connected or the search finds no or not enough
      supporting evidence, the ACTION and its reason are kept so the confirmed fact can
      be shown, with ``EVIDENCE_PENDING_LINE`` added and ``grounding.ok`` False
      (``status`` "unavailable" / "insufficient"). Drafting stays forbidden:
      ``allows_draft`` needs verified grounding. Contradicting evidence, search errors
      and invalid citations still HOLD ``evidence_conflict`` (fail closed).

    State ``host_ordered_correction`` (S03, #25 owns order/version/invalidation): the
    host already matched this notice to the earlier one it corrects. Correction
    headers are then ignored by the negation guard so the corrected content is
    judged, the ``correction_received`` shortcut is skipped, and
    ``invalidate_previous`` is left to the host (always False here).
    """
    from dataclasses import replace

    from langgraph.graph import END, START, StateGraph

    from .personal_classifier import (
        Candidate,
        classify_with_retry,
        negates_event,
        strip_correction_header,
    )
    from .personal_notice import evaluate_notice_candidate, precheck_notice

    if evidence_gate not in EVIDENCE_GATES:
        raise ValueError("unknown evidence gate")

    def host_ordered(state):
        return state.get("host_ordered_correction") is True

    def verified_for(state):
        verified = dict(state["verified"])
        if host_ordered(state):
            # The host has already handled order, version and invalidation (#25).
            verified["correction_verified"] = False
        return verified

    def gate(state: NoticeState):
        blocked = precheck_notice(**verified_for(state))
        return {"plan": blocked.as_dict() if blocked else None, "candidate": {}}

    def classify(state: NoticeState):
        from .personal_budget import ExecutionBudget

        # Every model call is bounded; usage (include_raw) is always collected.
        run_budget = budget if budget is not None else ExecutionBudget()
        usage = {}
        candidate = classify_with_retry(
            state["text"],
            model,
            budget=run_budget,
            usage=usage,
            host_ordered_correction=host_ordered(state),
        )
        return {"candidate": candidate.model_dump(), "classifier_usage": usage or {}}

    def decide(state: NoticeState):
        ordered = host_ordered(state)
        text = strip_correction_header(state["text"]) if ordered else state["text"]
        # 확인된 선호만 목표로 쓴다 (미확인 선호의 goal은 무시)
        preference = dict(state.get("preference") or {})
        if preference:
            # 호스트가 pass_pref를 넘긴 경우: 확인된 선호의 목표만 쓴다 (미확인 선호 goal 무시)
            pref_confirmed = preference.get("confirmed") is True
            goal = preference.get("goal") if pref_confirmed else None
            goal_confirmed = pref_confirmed and bool(goal)
        else:
            # 직접 호출(기존 계약): 호스트가 goal_confirmed를 확인해 넘긴 값을 그대로 쓴다
            pref_confirmed = False
            goal = state.get("goal")
            goal_confirmed = state.get("goal_confirmed") is True
        plan = evaluate_notice_candidate(
            Candidate.model_validate(state["candidate"]),
            goal=goal if goal_confirmed else None,
            goal_confirmed=goal_confirmed,
            event_in_doubt=negates_event(text),
            previous_artifact=state.get("previous_artifact") is True and not ordered,
            **verified_for(state),
        )
        if ordered:
            plan = replace(plan, invalidate_previous=False)
        # 판단 노드가 실제로 쓴 구조화 사실: 확인된 기억만 남긴다 (미확인 기억은 버림)
        confirmed_memories = [
            dict(m)
            for m in (state.get("memories") or [])
            if isinstance(m, dict) and m.get("confirmed_at") is not None
        ]
        profile = dict(state.get("profile") or {})
        structured = {
            "profile": {
                "profile_version": profile.get("profile_version"),
                "default_tone": profile.get("default_tone"),
                "quiet_hours": profile.get("quiet_hours"),
                "daily_notification_limit": profile.get("daily_notification_limit"),
            },
            "preference": {
                "version": preference.get("version"),
                "confirmed": pref_confirmed,
                "goal": preference.get("goal") if pref_confirmed else None,
                "tone": preference.get("tone") if pref_confirmed else None,
                "reminder_enabled": preference.get("reminder_enabled") if pref_confirmed else None,
                "reminder_days": preference.get("reminder_days") if pref_confirmed else None,
            },
            "memories": confirmed_memories,
            "excluded_unconfirmed_memories": sum(
                1
                for m in (state.get("memories") or [])
                if isinstance(m, dict) and m.get("confirmed_at") is None
            ),
        }
        return {"plan": plan.as_dict(), "structured_facts": structured}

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

        def inform(status, failures, supported=(), excluded=()):
            # S01: the confirmed fact stays visible; drafting needs verified grounding.
            checklist = tuple(plan.checklist)
            if EVIDENCE_PENDING_LINE not in checklist:
                checklist += (EVIDENCE_PENDING_LINE,)
            grounding = {
                "ok": False,
                "status": status,
                "failures": list(failures),
                "supported": [list(x) for x in supported],
                "excluded": [list(x) for x in excluded],
                "mode": "rules",
                "assurance": "rules_only",
            }
            kept = replace(plan, checklist=checklist).as_dict()
            return {"plan": kept, "citations": [], "grounding": grounding}

        plan = Plan(**state["plan"])
        required = state.get("unresolved_legal_question") is True
        if not search_required(plan, unresolved_legal_question=required):
            return {"citations": []}
        if evidence_gate == "inform" and (search is None or citation_selector is None):
            return inform("unavailable", ("search_unavailable",))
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
        if not verdict.ok and evidence_gate == "inform":
            failures = single_source_only(verdict.failures, citations, evidence, as_of)
            if insufficient_only(failures):
                out = inform("insufficient", failures, verdict.supported, verdict.excluded)
                return {**out, "retrieval_usage": usage}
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


def evaluate_deadline_graph(event, loan, profile, *, trace_metadata=None, **kwargs):
    """Validated #19 event to LangGraph decision, with no shared-state writes."""
    from .personal_contract import deadline_facts

    facts = deadline_facts(event, loan, profile, **kwargs)
    config = None
    if trace_metadata is not None:
        from .tracing import trace_config

        config = trace_config(
            run_name="personal_deadline_graph",
            tags=("personal", "deadline"),
            metadata=trace_metadata,
        )
    return build_personal_graph().invoke({"facts": facts}, config=config)["plan"]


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
