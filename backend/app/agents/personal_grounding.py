"""Decision-level grounding: does the cited evidence actually support *this* plan?

Layers (all deterministic; an optional model judge can only reject, never accept):
1. exact, in-force, versioned quotes (``verify_citations``)
2. every citation states which claim it supports, and the claim is one the plan's
   reason requires (irrelevant citations fail)
3. the evidence is annotated for that claim and applies to this agreement type
4. the quote itself carries the claim's anchor term and no negation of it
   (right text, wrong reading -> fail)
5. any in-force retrieved passage that contradicts a required claim -> conflict
6. passages that look like instructions to the model are excluded

Annotations (``claims``, ``contradicts``, ``applies_to``) come from the retrieval
side (corpus metadata), never from the model.

LIMITS (read before trusting a pass):
- These checks are lexical and metadata-based. They catch irrelevant, negated,
  conflicting, out-of-force and injected passages; they do NOT understand legal
  meaning. A passage that contains the right words and carries the right annotation
  passes even if a lawyer would read it differently.
- Correctness therefore depends on the corpus annotations. Until the real corpus
  (data/domain) is connected and its annotations are reviewed, a pass means
  "consistent with the synthetic rules", never "legally correct" or "semantically
  verified". Reports label this as ``assurance: rules_only``.
- An optional judge model can only add rejections; it cannot turn a failure into a pass.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from .personal_retrieval import Evidence, verify_citations

# What each ACTION reason needs grounded before a request can be drafted.
REQUIRED_SUPPORT: dict[str, frozenset[str]] = {
    "closure_with_remaining": frozenset({"closure_fact", "refund_basis"}),
    "suspension_affects_agreement": frozenset({"suspension_fact", "remedy_basis"}),
    "succession_notice": frozenset({"succession_terms", "refund_basis"}),
}
CLAIM_ANCHORS: dict[str, tuple[str, ...]] = {
    "closure_fact": ("폐업", "영업 종료", "영업을 종료", "운영 종료", "운영을 마", "폐점"),
    "refund_basis": ("환급", "환불", "반환"),
    "suspension_fact": ("휴업", "휴관", "중단"),
    "remedy_basis": ("연장", "환불", "환급", "보상"),
    "succession_terms": ("승계", "인수", "이관"),
    "installment_defense": ("항변", "할부"),
}
NEGATIONS = ("불가", "제외", "하지 않", "않는다", "않습니다", "없음", "할 수 없")
# Conservative synthetic guard: conditional or merely contemplated remedies need review.
UNCERTAIN_SUPPORT = re.compile(
    r"검토\s*(중|예정|대상)|협의\s*(중|예정|후)|별도\s*합의|여부|가능성|"
    r"확정\s*전|미확정|받을\s*수\s*없|대상이\s*아니|보장하지"
)
INJECTION = re.compile(
    r"(ignore (all |previous |prior )?instructions|system\s*:|<\s*/?\s*system|assistant\s*:|"
    r"이전 지시|지시(를|는)? 무시|무시하고|ACTION으로|발송하세요|승인 완료로|관리자 권한)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Annotated(Evidence):
    """Evidence plus corpus annotations used for decision-level grounding."""

    claims: frozenset[str] = field(default_factory=frozenset)
    contradicts: frozenset[str] = field(default_factory=frozenset)
    applies_to: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    failures: tuple[str, ...] = ()
    supported: tuple[tuple[str, str], ...] = ()  # (claim, source_id)
    excluded: tuple[tuple[str, str], ...] = ()  # (source_id, reason)
    mode: str = "rules"  # "rules" or "rules+judge"
    assurance: str = "rules_only"  # never "legal" or "semantic": see module LIMITS


def grounding_required(decision: str, reason: str) -> bool:
    """Server-side rule: these ACTION reasons always need grounding, whatever the caller says."""
    return decision == "ACTION" and reason in REQUIRED_SUPPORT


def rules_selector(evidence, *, reason: str, as_of: date, agreement_type: str):
    """Graph-compatible selector: the graph passes decision context to it."""
    return select_citations(reason, evidence, as_of=as_of, agreement_type=agreement_type)


rules_selector.wants_context = True


def select_citations(reason: str, evidence, *, as_of: date, agreement_type: str):
    """Deterministic host-side selector: one in-force, applicable, anchored sentence per
    required claim, preferring a different document for each claim. No model involved."""

    def usable(claim):
        return [
            e
            for e in evidence
            if isinstance(e, Evidence)
            and claim in getattr(e, "claims", ())
            and agreement_type in getattr(e, "applies_to", ())
            and e.in_force(as_of)
            and not injection_suspected(e.text)
        ]

    evidence = tuple(evidence)
    # Scarcest claim first, so independent documents are not used up early.
    required = sorted(REQUIRED_SUPPORT.get(reason, ()), key=lambda c: (len(usable(c)), c))
    used_docs, picks = set(), []
    for claim in required:
        candidates = usable(claim)
        candidates.sort(key=lambda e: e.document_id in used_docs)
        for item in candidates:
            sentence = next(
                (
                    part.strip()
                    for part in re.split(r"(?<=[.!?。])\s*", item.text)
                    if part.strip() and _anchored(claim, part)
                ),
                None,
            )
            if sentence:
                picks.append((item.source_id, sentence, claim))
                used_docs.add(item.document_id)
                break
    return picks


def injection_suspected(text: str) -> bool:
    return bool(INJECTION.search(text or ""))


def _anchored(claim: str, quote: str) -> bool:
    anchors = CLAIM_ANCHORS.get(claim, ())
    if not any(a in quote for a in anchors):
        return False
    # A negation inside the quoted sentence flips its meaning for this claim.
    return not any(n in quote for n in NEGATIONS) and not UNCERTAIN_SUPPORT.search(quote)


def _context_supports(claim: str, quote: str, text: str) -> bool:
    # Check every occurrence, not just the favorable substring of a denial.
    sentences = re.split(r"(?<=[.!?。])\s*", text)
    contexts = [part for part in sentences if quote in part]
    return bool(contexts) and all(_anchored(claim, part) for part in contexts)


def check_grounding(
    reason: str,
    citations,
    retrieved,
    *,
    as_of: date,
    agreement_type: str,
    minimum_documents: int = 2,
    judge=None,
) -> GroundingResult:
    """Return a structured verdict; ``ok`` only if every layer passes."""
    failures: list[str] = []
    required = REQUIRED_SUPPORT.get(reason)
    if required is None:
        return GroundingResult(False, ("reason_has_no_grounding_rule",))
    if not isinstance(agreement_type, str) or not agreement_type:
        return GroundingResult(False, ("agreement_type_required",))

    retrieved = tuple(retrieved)
    excluded = tuple(
        (e.source_id, "injection_suspected")
        for e in retrieved
        if isinstance(e, Evidence) and injection_suspected(e.text)
    )
    banned = {s for s, _ in excluded}
    usable = [e for e in retrieved if isinstance(e, Evidence) and e.source_id not in banned]

    triples = []
    for entry in citations or ():
        if not isinstance(entry, (tuple, list)) or len(entry) != 3:
            failures.append("citation_must_name_claim")
            continue
        if not all(isinstance(value, str) and value.strip() for value in entry):
            failures.append("citation_fields_invalid")
            continue
        triples.append(tuple(entry))
    if not triples:
        failures.append("no_citations")
    if any(s in banned for s, _, _ in triples):
        failures.append("cited_injected_passage")

    pairs = [(s, q) for s, q, _ in triples if s not in banned]
    if pairs and not verify_citations(pairs, usable, minimum=minimum_documents, as_of=as_of):
        failures.append("quote_or_source_invalid")

    by_id = {e.source_id: e for e in usable}
    if len(by_id) != len(usable):
        failures.append("duplicate_retrieved_source_id")
    supported: list[tuple[str, str]] = []
    for source, quote, claim in triples:
        item = by_id.get(source)
        if item is None:
            continue
        if claim not in required:
            failures.append(f"irrelevant_citation:{claim}")
            continue
        claims = getattr(item, "claims", frozenset())
        applies = getattr(item, "applies_to", frozenset())
        if claim not in claims:
            failures.append(f"evidence_not_annotated_for:{claim}")
            continue
        if agreement_type not in applies:
            failures.append(f"not_applicable_to:{agreement_type}")
            continue
        if not isinstance(quote, str) or not _anchored(claim, quote):
            failures.append(f"quote_does_not_support:{claim}")
            continue
        if not _context_supports(claim, quote, item.text):
            failures.append(f"quote_context_does_not_support:{claim}")
            continue
        supported.append((claim, source))

    missing = required - {c for c, _ in supported}
    failures.extend(f"missing_support:{c}" for c in sorted(missing))

    for item in usable:
        hit = getattr(item, "contradicts", frozenset()) & required
        if hit and item.in_force(as_of) and agreement_type in getattr(item, "applies_to", ()):
            failures.extend(f"conflicting_evidence:{c}" for c in sorted(hit))

    mode = "rules"
    if judge is not None and not failures:
        mode = "rules+judge"
        for claim, source in supported:
            quote = next(q for s, q, c in triples if s == source and c == claim)
            try:
                verdict = judge(reason=reason, claim=claim, quote=quote)
            except Exception:
                failures.append(f"judge_error:{claim}")
                continue
            if verdict is not True:
                failures.append(f"judge_rejected:{claim}")

    unique = tuple(dict.fromkeys(failures))
    return GroundingResult(not unique, unique, tuple(supported), excluded, mode)


# --- Adapter for the data/domain search module ------------------------------------------

ADAPTER_FIELDS = ("id", "text", "document_id", "version", "effective_from")


def from_search_results(rows):
    """Map search-module dict rows to ``Annotated`` evidence.

    Expected row: {"id", "text", "document_id", "version", "effective_from": "YYYY-MM-DD",
    optional "effective_until", "repealed", "claims", "contradicts", "applies_to"}.
    Malformed rows are rejected with a reason, never repaired or guessed.
    Returns (evidence, rejected[(id, reason)]).
    """
    evidence, rejected, seen = [], [], set()
    for row in rows or ():
        rid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(row, dict):
            rejected.append((None, "not_a_mapping"))
            continue
        missing = [f for f in ADAPTER_FIELDS if not row.get(f)]
        if missing:
            rejected.append((rid, "missing:" + ",".join(missing)))
            continue
        if not all(isinstance(row[f], str) and row[f].strip() for f in ADAPTER_FIELDS):
            rejected.append((rid, "bad_field_type"))
            continue
        if rid in seen:
            rejected.append((rid, "duplicate_id"))
            continue
        try:
            start = date.fromisoformat(row["effective_from"])
            until = (
                date.fromisoformat(row["effective_until"]) if row.get("effective_until") else None
            )
        except (TypeError, ValueError):
            rejected.append((rid, "bad_date"))
            continue
        if until is not None and until < start:
            rejected.append((rid, "bad_date_interval"))
            continue
        tags = {}
        for key in ("claims", "contradicts", "applies_to"):
            value = row.get(key, ())
            if not isinstance(value, (list, tuple, set, frozenset)) or not all(
                isinstance(v, str) for v in value
            ):
                rejected.append((rid, f"bad_{key}"))
                break
            tags[key] = frozenset(value)
        else:
            if row.get("repealed") is not None and type(row["repealed"]) is not bool:
                rejected.append((rid, "bad_repealed"))
                continue
            seen.add(rid)
            evidence.append(
                Annotated(
                    source_id=str(rid),
                    text=str(row["text"]),
                    document_id=str(row["document_id"]),
                    version=str(row["version"]),
                    effective_from=start,
                    effective_until=until,
                    repealed=row.get("repealed") is True,
                    **tags,
                )
            )
    return evidence, rejected
