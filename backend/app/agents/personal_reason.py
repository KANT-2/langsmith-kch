"""Contract boundary: do not write unsupported PM reason names into shared enums."""


class ReasonContractPending(ValueError):
    """The shared enum or an explicit team-approved mapping is needed."""


def resolve_shared_reason(reason, enum_type, *, approved_aliases=None):
    """Only an exact enum value or a caller-supplied approved alias may pass."""
    if not isinstance(reason, str) or not reason:
        raise ValueError("reason required")
    aliases = approved_aliases or {}
    candidate = aliases.get(reason, reason)
    try:
        return enum_type(candidate)
    except (ValueError, TypeError) as exc:
        raise ReasonContractPending("reason not in approved shared contract") from exc


NOTICE_REASON_ALIASES = {
    "duplicate_event": "duplicate_notice",
    "newer_event_exists": "newer_notice_exists",
}


def resolve_case_reason(reason, enum_type, *, kind):
    """Apply the agreed aliases only at the notice Case boundary."""
    if kind not in {"notice", "loan"}:
        raise ValueError("unknown case kind")
    aliases = NOTICE_REASON_ALIASES if kind == "notice" else {}
    return resolve_shared_reason(reason, enum_type, approved_aliases=aliases)
