"""Connection contract between the host's main graph/pipeline and Personal.

The host (tech lead) owns storage, approval and sending. It hands Personal a fully
verified, authorized snapshot and reads back one namespaced result. Personal never
writes host keys, never stores state between events and never sends anything.

Host side, inside its own LangGraph::

    graph.add_node("personal", personal_node(model, budget_factory=ExecutionBudget))
    # input:  state["personal_input"]  (PersonalNoticeInput.model_dump())
    # output: state["personal"]        (PersonalResult as dict), nothing else

Or outside a graph: ``decide_notice(PersonalNoticeInput(...), model)``.
A draft may be prepared only when ``allows_draft(result)`` is True.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PERSONAL_INPUT_KEY = "personal_input"
PERSONAL_OUTPUT_KEY = "personal"

LOAN_DRAFT_KINDS = {
    "new_agreement_candidate": "loan_doc",
    "reschedule_requested": "reply",
    "deadline_reminder_due": "reminder",
}
STATE_UPDATE_REASONS = frozenset({"correction_received", "partial_repayment", "fully_repaid"})
NOTICE_DRAFT_REASONS = frozenset(
    {"closure_with_remaining", "suspension_affects_agreement", "succession_notice"}
)


class PersonalNoticeInput(BaseModel):
    """Everything here must already be verified by the host. ``text`` is untrusted."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    owner_id: str = Field(min_length=1)
    authorized_owner_id: str = Field(min_length=1)
    agreement_id: str = Field(min_length=1)
    agreement_type: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=16000)
    as_of: str
    verified_related: bool | None
    verified_impact: bool | None
    remaining_sessions: int | None = Field(default=None, ge=0)
    verified_source: bool | None
    exact_duplicate: bool = False
    semantic_duplicate: bool = False
    all_routes_resolved: bool = False
    # Host-verified: this notice corrects or retracts an earlier notice for the agreement.
    correction_verified: bool = False
    # Host-verified: an earlier notice for this agreement produced a draft or approval.
    # A later notice that denies, retracts or postpones the event invalidates it.
    previous_artifact: bool = False
    goal: str | None = None
    goal_confirmed: bool = False
    unresolved_legal_question: bool = False
    # S01 (PM 12/17): "inform" keeps a confirmed ACTION visible when legal grounding is
    # unavailable or insufficient; drafting stays forbidden. Default unchanged.
    evidence_gate: Literal["hold", "inform"] = "hold"
    # S03 (PM 12/17): the host graph (#25) matched this notice to the earlier one it
    # corrects and owns order, versions and invalidation. Personal re-judges the
    # corrected content and never sets ``invalidate_previous`` itself.
    host_ordered_correction: bool | None = None
    # Wave 2 / 02b: Wave 1 PersonalProfile · pass_pref 선호 · 확인된 기억만 구조화된 사실로 받는다.
    # 서버가 확인해 채운 값이며 원문(text)처럼 신뢰하지 않는 입력이 아니다.
    profile: dict | None = None
    preference: dict | None = None
    memories: list[dict] = []

    @field_validator("as_of")
    @classmethod
    def _iso_date(cls, value):
        date.fromisoformat(value)
        return value


class PersonalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: dict
    failure: str | None
    citations: list = []
    grounding: dict | None = None
    classifier_usage: dict = {}
    retrieval_usage: dict = {}
    # 판단 노드가 실제로 쓴 구조화 사실 (프로필·확인된 선호·확인된 기억만)
    facts: dict = {}


def allows_draft(result: PersonalResult | dict) -> bool:
    """The only gate a host should use before drafting a request or reminder."""
    from .personal_grounding import REQUIRED_SUPPORT, grounding_required

    data = result.model_dump() if isinstance(result, PersonalResult) else result
    if not isinstance(data, dict) or not isinstance(data.get("plan"), dict):
        return False
    plan = data["plan"]
    if data.get("failure") is not None or plan.get("decision") != "ACTION":
        return False
    reason = plan.get("reason")
    if not isinstance(reason, str) or reason not in NOTICE_DRAFT_REASONS:
        return False
    grounding = data.get("grounding")
    if grounding_required(plan["decision"], reason):
        # RAG-required ACTION: only a verified, passing grounding allows a draft.
        if not isinstance(grounding, dict) or grounding.get("ok") is not True:
            return False
        if grounding.get("failures") not in ([], ()) or grounding.get("assurance") != "rules_only":
            return False
        supported = grounding.get("supported")
        citations = data.get("citations")
        if not isinstance(supported, (list, tuple)) or not isinstance(citations, (list, tuple)):
            return False
        if any(
            not isinstance(pair, (list, tuple))
            or len(pair) != 2
            or not all(isinstance(value, str) and value for value in pair)
            for pair in supported
        ):
            return False
        if any(
            not isinstance(cite, (list, tuple))
            or len(cite) != 3
            or not all(isinstance(value, str) and value for value in cite)
            for cite in citations
        ):
            return False
        pairs = {(claim, source) for claim, source in supported}
        cited = {(claim, source) for source, _, claim in citations}
        return (
            {claim for claim, _ in pairs} == REQUIRED_SUPPORT[reason]
            and pairs <= cited
            and len({source for _, source in pairs}) >= 2
        )
    # This entry point is notice-only; unknown ACTION reasons fail closed.
    return False


def draft_gate(result: PersonalResult | dict) -> dict:
    """``allows_draft`` plus the shared reason a host shows when a draft is refused.

    ``reason`` is ``ReasonCode.CITATION_NOT_VERIFIED`` when an otherwise draft-eligible
    notice ACTION lacks verified grounding (S01: no draft before legal grounds are
    verified), and None when drafting is allowed or the plan is not draft-eligible.
    """
    from app.schemas.common import ReasonCode

    if allows_draft(result):
        return {"allowed": True, "reason": None}
    data = result.model_dump() if isinstance(result, PersonalResult) else result
    plan = data.get("plan") if isinstance(data, dict) else None
    eligible = (
        isinstance(plan, dict)
        and data.get("failure") is None
        and plan.get("decision") == "ACTION"
        and isinstance(plan.get("reason"), str)
        and plan["reason"] in NOTICE_DRAFT_REASONS
    )
    return {
        "allowed": False,
        "reason": ReasonCode.CITATION_NOT_VERIFIED.value if eligible else None,
    }


def require_server_owner_id(inp: PersonalNoticeInput) -> PersonalNoticeInput:
    """Opt-in strict check: both owner fields must be server-generated owner UUIDs.

    The owner key is a server-generated UUID kept separate from any auth or session
    token (PM 12/17). Existing callers that still use other ids are not rejected
    unless they opt in here or via ``decide_notice(..., strict_owner_id=True)``.
    """
    from .personal_identity import is_server_owner_id

    if not (is_server_owner_id(inp.owner_id) and is_server_owner_id(inp.authorized_owner_id)):
        raise PermissionError("server owner id required")
    return inp


def allows_loan_draft(plan: dict) -> bool:
    """Loan plans use an explicit reason/artifact pair; never accept notice plans."""
    if not isinstance(plan, dict) or plan.get("decision") != "ACTION":
        return False
    reason = plan.get("reason")
    return (
        isinstance(reason, str)
        and reason in LOAN_DRAFT_KINDS
        and plan.get("artifact_kind") == LOAN_DRAFT_KINDS[reason]
    )


def decide_notice(
    inp: PersonalNoticeInput,
    model,
    *,
    budget=None,
    search=None,
    citation_selector=None,
    judge=None,
    strict_owner_id=False,
) -> PersonalResult:
    """Decide one notice. Without ``budget`` a fresh default ``ExecutionBudget`` (12 calls,
    20,000 tokens, 90 s) bounds the run; it never calls the provider unbounded.

    Owner ids never reach the model: the classifier receives only ``inp.text``."""
    from .personal_budget import ExecutionBudget
    from .personal_graph import build_notice_graph, run_notice_graph

    if strict_owner_id is True:
        require_server_owner_id(inp)
    if budget is None:
        budget = ExecutionBudget()

    verified = inp.model_dump(
        include={
            "owner_id",
            "authorized_owner_id",
            "agreement_id",
            "verified_related",
            "verified_impact",
            "remaining_sessions",
            "verified_source",
            "exact_duplicate",
            "semantic_duplicate",
            "all_routes_resolved",
            "correction_verified",
        }
    )
    graph = build_notice_graph(
        model,
        budget=budget,
        search=search,
        citation_selector=citation_selector,
        judge=judge,
        evidence_gate=inp.evidence_gate,
    )
    out = run_notice_graph(
        graph,
        {
            "text": inp.text,
            "verified": verified,
            "goal": inp.goal,
            "goal_confirmed": inp.goal_confirmed,
            "unresolved_legal_question": inp.unresolved_legal_question,
            "as_of": inp.as_of,
            "agreement_type": inp.agreement_type,
            "previous_artifact": inp.previous_artifact,
            "host_ordered_correction": inp.host_ordered_correction is True,
            "profile": dict(inp.profile) if inp.profile else {},
            "preference": dict(inp.preference) if inp.preference else {},
            "memories": [dict(m) for m in inp.memories],
        },
        budget=budget,
        config=_notice_trace_config(inp),
    )
    return PersonalResult(
        plan=out["plan"],
        failure=out.get("failure"),
        citations=list(out.get("citations") or []),
        grounding=out.get("grounding"),
        classifier_usage=out.get("classifier_usage") or {},
        retrieval_usage=out.get("retrieval_usage") or {},
        facts=out.get("structured_facts") or {},
    )


def _notice_trace_config(inp: PersonalNoticeInput) -> dict:
    """LangSmith 트레이스 메타데이터 (키가 있을 때만 model 정보를 더한다)."""
    from .tracing import trace_config

    memories = [m for m in inp.memories if isinstance(m, dict) and m.get("confirmed_at")]
    pref = inp.preference if isinstance(inp.preference, dict) else {}
    profile = inp.profile if isinstance(inp.profile, dict) else {}
    return trace_config(
        run_name="personal_notice_graph",
        tags=("personal", "notice"),
        metadata={
            "agreement_id": inp.agreement_id,
            "agreement_type": inp.agreement_type,
            "profile_version": profile.get("profile_version"),
            "preference_version": pref.get("version"),
            "preference_confirmed": pref.get("confirmed"),
            "memory_count": len(memories),
        },
    )


def personal_node(model, *, budget_factory=None, **deps):
    """LangGraph node for the host graph. Reads one key, writes one key.

    A fresh budget per event (``budget_factory()``, or the default ``ExecutionBudget``
    when no factory is given) keeps one event's spending from leaking into the next;
    the result fully replaces any previous ``personal`` value.
    """

    def node(state: dict[str, Any]):
        raw = state.get(PERSONAL_INPUT_KEY)
        if raw is None:
            raise ValueError("personal_input missing")
        inp = raw if isinstance(raw, PersonalNoticeInput) else PersonalNoticeInput(**raw)
        budget = budget_factory() if budget_factory is not None else None
        result = decide_notice(inp, model, budget=budget, **deps)
        return {PERSONAL_OUTPUT_KEY: result.model_dump()}

    return node
