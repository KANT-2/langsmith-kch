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
