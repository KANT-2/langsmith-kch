"""Read-only Personal history projection. The host authenticates and persists events."""

from dataclasses import dataclass
from datetime import datetime

from .personal_identity import semantic_key


@dataclass(frozen=True)
class VerifiedEvent:
    owner_id: str
    agreement_id: str
    kind: str
    terms_version: int
    replay_id: str | None
    event_id: str
    payload_hash: str
    occurred_at: str
    verified_facts: dict

    @property
    def scope(self):
        return (
            self.owner_id,
            self.agreement_id,
            self.kind,
            self.terms_version,
            self.replay_id,
        )

    def semantic_key(self):
        return semantic_key(
            owner_id=self.owner_id,
            agreement_id=self.agreement_id,
            kind=self.kind,
            terms_version=self.terms_version,
            verified_facts=self.verified_facts,
        )


def _time(value):
    try:
        timestamp = datetime.fromisoformat(value)
        return timestamp if timestamp.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def derive_history_flags(event, history, *, authorized_owner_id):
    """Derive, rather than accept, duplicate and ordering flags from trusted records.

    Only previously committed records should be supplied by the host. Replay
    scopes cannot silence live events. This function does not reserve an ID or
    guarantee write atomicity; the store owns that boundary.
    """
    if not authorized_owner_id or event.owner_id != authorized_owner_id:
        raise PermissionError("owner mismatch")
    if not event.event_id or not event.payload_hash:
        raise ValueError("event identity required")
    scoped = [past for past in history if past.scope == event.scope]
    if any(
        past.event_id == event.event_id and past.payload_hash != event.payload_hash
        for past in scoped
    ):
        raise ValueError("event identity reused with different payload")
    exact = any(
        past.event_id == event.event_id or past.payload_hash == event.payload_hash
        for past in scoped
    )
    semantic = any(past.semantic_key() == event.semantic_key() for past in scoped)
    if exact:
        return {"exact_duplicate": exact, "semantic_duplicate": semantic}
    now = _time(event.occurred_at)
    times = [_time(past.occurred_at) for past in scoped]
    if now is None or any(t is None for t in times):
        return {"order_uncertain": True}
    if times:
        latest = max(times)
        if now == latest:
            return {"order_uncertain": True, "semantic_duplicate": semantic}
        if now < latest:
            return {"older_than_latest": True}
    return {"semantic_duplicate": semantic}


def unresolved_routes(*, known_routes, resolved_routes, changed_routes):
    """S08: only verified new facts for remaining routes invite re-evaluation."""
    known, resolved, changed = (set(v) for v in (known_routes, resolved_routes, changed_routes))
    if not known or not resolved <= known or not changed <= known:
        raise ValueError("route identities must belong to the current agreement")
    remaining = known - resolved
    affected = remaining & changed
    return {
        "all_routes_resolved": not remaining,
        "previously_handled": True,
        "no_new_facts": not affected,
        "unresolved_routes": tuple(sorted(remaining)),
        "affected_routes": tuple(sorted(affected)),
    }


def evaluate_history_graph(facts, event, history, *, authorized_owner_id, route_context=None):
    """Host-facing graph boundary: derive history and route flags before decision."""
    from .personal_graph import build_personal_graph

    if (
        facts.get("owner_id") != event.owner_id
        or facts.get("agreement_id") != event.agreement_id
        or facts.get("kind") != event.kind
    ):
        raise ValueError("event facts scope mismatch")
    if "terms_version" in facts and facts["terms_version"] != event.terms_version:
        raise ValueError("event terms version mismatch")
    flags = derive_history_flags(event, history, authorized_owner_id=authorized_owner_id)
    derived = dict(facts)
    for field in (
        "exact_duplicate",
        "semantic_duplicate",
        "order_uncertain",
        "older_than_latest",
        "all_routes_resolved",
        "previously_handled",
        "no_new_facts",
    ):
        derived.pop(field, None)
    derived.update(flags, authorized_owner_id=authorized_owner_id)
    if route_context is not None and event.kind != "notice":
        raise ValueError("route context is notice-only")
    route = unresolved_routes(**route_context) if route_context is not None else {}
    derived.update(route)
    plan = build_personal_graph().invoke({"facts": derived})["plan"]
    return {"plan": plan, "affected_routes": route.get("affected_routes", ())}


def evaluate_notice_history_graph(
    model,
    text,
    verified,
    event,
    history,
    *,
    authorized_owner_id,
    route_context=None,
    goal=None,
    goal_confirmed=False,
    correction_verified=False,
    previous_artifact=False,
    budget=None,
    search=None,
    citation_selector=None,
    unresolved_legal_question=False,
    as_of=None,
    agreement_type=None,
    judge=None,
):
    """Combine the authenticated ledger gate and classifier in a single notice path.

    Execution failures (model timeout, budget, malformed output after retry) come back
    as HOLD with ``failure`` set; authorization and scope errors still raise. The run
    is held to ``budget`` (a fresh default ``ExecutionBudget`` when none is given):
    its call/token limits and its deadline, like the #20 entry.
    """
    from .personal_budget import ExecutionBudget
    from .personal_graph import build_notice_graph, run_notice_graph
    from .personal_policy import precheck

    if (
        event.kind != "notice"
        or verified.get("owner_id") != event.owner_id
        or verified.get("agreement_id") != event.agreement_id
        or authorized_owner_id != event.owner_id
    ):
        raise PermissionError("notice event scope mismatch")
    flags = derive_history_flags(event, history, authorized_owner_id=authorized_owner_id)
    route = unresolved_routes(**route_context) if route_context is not None else {}
    blocked = precheck(
        {
            "owner_id": event.owner_id,
            "authorized_owner_id": authorized_owner_id,
            "agreement_id": event.agreement_id,
            "kind": "notice",
            "correction_verified": correction_verified is True,
            **flags,
            **route,
        }
    )
    if blocked is not None:
        return {"plan": blocked.as_dict(), "affected_routes": route.get("affected_routes", ())}
    if budget is None:
        budget = ExecutionBudget()
    clean = {**verified, "authorized_owner_id": authorized_owner_id}
    for field in ("exact_duplicate", "semantic_duplicate", "all_routes_resolved"):
        clean.pop(field, None)
    graph = build_notice_graph(
        model, budget=budget, search=search, citation_selector=citation_selector, judge=judge
    )
    result = run_notice_graph(
        graph,
        {
            "text": text,
            "verified": clean,
            "goal": goal,
            "goal_confirmed": goal_confirmed is True,
            "unresolved_legal_question": unresolved_legal_question is True,
            "as_of": as_of,
            "agreement_type": agreement_type,
            "previous_artifact": previous_artifact is True,
        },
        budget=budget,
    )
    return {
        "plan": result["plan"],
        "affected_routes": route.get("affected_routes", ()),
        "citations": result.get("citations", []),
        "failure": result["failure"],
        "grounding": result.get("grounding"),
    }
