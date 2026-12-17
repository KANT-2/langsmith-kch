"""Read-only retrieval gate and exact, distinct, in-force citation verification."""

from dataclasses import dataclass
from datetime import date

from .personal_policy import Plan


@dataclass(frozen=True)
class Evidence:
    """One retrieved passage. Metadata is required for a passage to be citable.

    ``effective_until`` is exclusive: a clause amended or repealed on that date no
    longer applies from that date. ``repealed`` marks a source withdrawn entirely.
    """

    source_id: str
    text: str
    document_id: str | None = None
    version: str | None = None
    effective_from: date | None = None
    effective_until: date | None = None
    repealed: bool = False

    def in_force(self, as_of: date) -> bool:
        return (
            bool(self.document_id)
            and bool(self.version)
            and isinstance(self.effective_from, date)
            and self.effective_from <= as_of
            and (self.effective_until is None or as_of < self.effective_until)
            and self.repealed is False
        )


def search_required(plan, *, unresolved_legal_question: bool = False):
    """Grounding need is decided by the verified reason, not by the caller.

    ACTION reasons listed in ``REQUIRED_SUPPORT`` always need it; the caller's flag
    can only add a requirement, never remove one.
    """
    from .personal_grounding import grounding_required

    if plan.decision != "ACTION":
        return False
    return grounding_required(plan.decision, plan.reason) or unresolved_legal_question is True


def verify_citations(citations, retrieved, *, minimum, as_of):
    """True only if every citation is an exact quote of an in-force, versioned source.

    - ``as_of`` (the decision's KST date) is mandatory: no date, no verification.
    - Each cited source needs document id, version and an effective window covering
      ``as_of``; repealed or not-yet-effective sources fail.
    - Two cited passages of one document must agree on version (else conflict).
    - ``minimum`` counts distinct documents, so several clauses of one document
      cannot stand in for independent grounds; the same quote twice also fails.
    """
    if not isinstance(as_of, date) or type(minimum) is not int or minimum < 1:
        return False
    sources = {}
    for item in retrieved:
        if not isinstance(item, Evidence) or not item.source_id or item.source_id in sources:
            return False
        sources[item.source_id] = item
    if not citations:
        return False
    versions, quotes, documents = {}, set(), set()
    for entry in citations:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            return False
        source, quote = entry
        item = sources.get(source)
        if item is None or not isinstance(quote, str) or not quote.strip():
            return False
        if quote not in item.text or quote in quotes or not item.in_force(as_of):
            return False
        if versions.setdefault(item.document_id, item.version) != item.version:
            return False
        quotes.add(quote)
        documents.add(item.document_id)
    return len(documents) >= minimum


def metered_call(fn, budget, *args, **kwargs):
    """Reserve the tool's declared token ceiling and settle what it reports.

    A tool that uses a model declares ``token_ceiling`` and sets ``last_tokens``
    after each call. Pure lookups declare nothing and are settled as zero tokens,
    reported as ``metered: False`` so evaluations do not mistake them for free calls.
    """
    ceiling = getattr(fn, "token_ceiling", 0)
    reservation = budget.reserve(ceiling)
    result = fn(*args, **kwargs)
    used = getattr(fn, "last_tokens", None) if ceiling else 0
    if ceiling and type(used) is not int:
        raise ValueError("model-backed tool did not report token usage")
    budget.settle(reservation, used)
    return result, {"metered": bool(ceiling), "tokens": used}


def retrieve_for_plan(plan, query, search, budget, *, unresolved_legal_question):
    if not search_required(plan, unresolved_legal_question=unresolved_legal_question):
        return (), {"metered": False, "tokens": 0}
    if not isinstance(query, str) or not query.strip():
        raise ValueError("retrieval query required")
    result, usage = metered_call(search, budget, query)
    return tuple(result), usage


def grounded_plan(plan, evidence, citations, *, minimum, as_of):
    if verify_citations(citations, evidence, minimum=minimum, as_of=as_of):
        return plan
    return Plan("HOLD", "evidence_conflict", ("검색 근거를 다시 확인해 주세요.",))
