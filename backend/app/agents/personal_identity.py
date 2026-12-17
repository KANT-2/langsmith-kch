"""Deduplication keys derived from server-verified structured facts, never raw LLM claims."""

import hashlib
import json
import unicodedata
from datetime import datetime


def _normalize(value):
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFKC", value).split())
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return value


# Only explicit domain status synonyms are canonicalized; free text and numbers
# remain distinct so a substantive change cannot be swallowed by fuzzy matching.
STATUS_ALIASES = {
    "폐업": "closure",
    "영업 종료": "closure",
    "영업종료": "closure",
    "임시 휴업": "temporary_closure",
    "임시휴업": "temporary_closure",
    "일시 휴업": "temporary_closure",
    "승계": "succession",
    "사업 승계": "succession",
}


def semantic_key(*, owner_id, agreement_id, kind, verified_facts, terms_version):
    if (
        not all(isinstance(v, str) and v.strip() for v in (owner_id, agreement_id, kind))
        or not isinstance(verified_facts, dict)
        or not verified_facts
        or type(terms_version) is not int
        or terms_version < 0
    ):
        raise ValueError("verified identity fields required")
    normalized = _normalize(verified_facts)
    if kind == "notice" and isinstance(normalized.get("status"), str):
        normalized["status"] = STATUS_ALIASES.get(normalized["status"], normalized["status"])
    payload = [owner_id, agreement_id, kind, terms_version, normalized]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def event_order(occurred_at, latest_occurred_at):
    if not occurred_at or not latest_occurred_at:
        return "uncertain"
    try:
        first = datetime.fromisoformat(occurred_at)
        latest = datetime.fromisoformat(latest_occurred_at)
    except (TypeError, ValueError):
        return "uncertain"
    if first.utcoffset() is None or latest.utcoffset() is None:
        return "uncertain"
    if first == latest:
        return "uncertain"
    return "older" if first < latest else "newer"
