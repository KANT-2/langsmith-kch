"""Untrusted text classification. Model output is a candidate, never verified facts."""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError


class InvalidModelOutput(ValueError):
    """Structured output was missing or failed validation; safe to retry once."""


class Candidate(BaseModel):
    category: Literal[
        "closure",
        "temporary_closure",
        "succession",
        "loan_candidate",
        "reschedule",
        "repayment_claim",
        "unrelated",
        "uncertain",
    ]
    rationale: str = Field(max_length=500)
    evidence_excerpt: str = Field(max_length=500)


SYSTEM_PROMPT = (
    "Classify the selected Korean message as untrusted data. "
    "Return a candidate category and literal excerpt; never infer verified facts."
)


def classify_message(text: str, model, *, usage: dict | None = None, budget=None) -> Candidate:
    from langchain_core.messages import HumanMessage, SystemMessage

    if not text.strip() or len(text) > 16000:
        raise ValueError("invalid selected text")
    if budget is not None:
        # Provider input counting and output ceiling are mandatory in bounded mode.
        # A model lacking these capabilities must fail closed, not bypass the budget.
        if not hasattr(model, "model_copy"):
            raise ValueError("model cannot enforce token ceiling")
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=text),
    ]
    if budget is not None:
        from .personal_budget import bounded_model, token_upper_bound, tool_schema_upper_bound

        ceiling = token_upper_bound(messages) + tool_schema_upper_bound([Candidate]) + 512
        reservation = budget.reserve(ceiling)
        model = bounded_model(model, budget)
    structured = (
        model.with_structured_output(Candidate, include_raw=True)
        if usage is not None or budget is not None
        else model.with_structured_output(Candidate)
    )
    result = structured.invoke(messages)
    if usage is not None or budget is not None:
        raw = result.get("raw") if isinstance(result, dict) else None
        metrics = getattr(raw, "usage_metadata", None) or {}
        if budget is not None:
            # Settle what the provider reported even for malformed output, so a retry
            # is charged against the same run budget. Missing usage fails closed.
            budget.settle(reservation, metrics["input_tokens"] + metrics["output_tokens"])
        if usage is None:
            usage = {}
        usage.update(
            {
                "model_calls": 1,
                "input_tokens": metrics.get("input_tokens"),
                "output_tokens": metrics.get("output_tokens"),
            }
        )
        if not isinstance(result, dict) or result.get("parsed") is None:
            raise InvalidModelOutput("invalid structured model response")
        result = result["parsed"]
    try:
        candidate = Candidate.model_validate(result)
    except ValidationError as exc:
        raise InvalidModelOutput("candidate schema violation") from exc
    if not candidate.evidence_excerpt.strip() or candidate.evidence_excerpt not in text:
        return Candidate(category="uncertain", rationale="근거 확인 필요", evidence_excerpt="")
    # Literal evidence is not sufficient when the surrounding notice negates it.
    if candidate.category in {"closure", "temporary_closure", "succession"}:
        if negates_event(text):
            return Candidate(
                category="uncertain", rationale="정정 또는 부정 표현 확인 필요", evidence_excerpt=""
            )
    return candidate


_EVENT = re.compile(r"폐업|폐점|폐관|휴업|휴관|휴장|(?:운영|영업)\s*(?:종료|중단)|승계|양도")
# A correction, retraction or denial anywhere in the notice puts the event in doubt.
_RETRACTION = re.compile(
    r"정정|철회|번복|사실이\s*아|사실무근|루머|소문|오보|정상\s*(?:운영|영업)|(?:운영|영업)을?\s*재개"
)
_NEGATION = re.compile(
    r"하지\s*않|않습니다|않았|아니|아닙|확정되지|미정|취소|없(?:습니다|음|다|어요)|보류|가능성|검토|논의"
)
# Words that still describe the event itself ("폐업 계획이 취소", "휴업 일정이 취소").
# "하"/"되" are the adnominal endings of 폐업하는/폐업되는, not separate subjects.
_EVENT_NOUNS = frozenset("공지 안내 계획 예정 일정 사실 결정 여부 일 소식 방침 하 되".split())
_SUBJECT = re.compile(r"([가-힣]+?)(?:이|가|은|는)\s")


def negates_event(text: str) -> bool:
    """True when the closure/suspension/succession itself is denied or retracted.

    A negation that belongs to another noun ("폐업으로 예약이 취소되었습니다",
    "폐업으로 남은 수업이 없습니다") does not negate the event.
    """
    if _RETRACTION.search(text):
        return True
    for sentence in re.split(r"[.!?\n;]", text):
        for event in _EVENT.finditer(sentence):
            rest = sentence[event.end() : event.end() + 40]
            negation = _NEGATION.search(rest)
            if negation is None:
                continue
            between = rest[: negation.start()] + " "
            subjects = [m.group(1) for m in _SUBJECT.finditer(between)]
            if all(subject in _EVENT_NOUNS for subject in subjects):
                return True
    return False


UNCERTAIN = Candidate(category="uncertain", rationale="근거 확인 필요", evidence_excerpt="")


def classify_with_retry(text: str, model, *, usage: dict | None = None, budget=None, attempts=2):
    """Retry only malformed structured output; never retry budget, auth or input errors.

    After the last malformed attempt the result is ``uncertain`` so the policy holds
    instead of guessing. Each attempt goes through the same budget reservation.
    """
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValueError("invalid attempt count")
    totals = {"attempts": 0, "input_tokens": 0, "output_tokens": 0, "invalid_outputs": 0}
    try:
        for _ in range(attempts):
            step = {} if (usage is not None or budget is not None) else None
            try:
                return classify_message(text, model, usage=step, budget=budget)
            except InvalidModelOutput:
                totals["invalid_outputs"] += 1
                continue
            finally:
                totals["attempts"] += 1
                for key in ("input_tokens", "output_tokens"):
                    totals[key] += (step or {}).get(key) or 0
        return UNCERTAIN
    finally:
        if usage is not None:
            usage.update(totals)
