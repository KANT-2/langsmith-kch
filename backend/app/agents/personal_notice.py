"""PM notice bridge: candidate category plus independently verified contract facts."""

from .personal_policy import Plan, precheck


def precheck_notice(
    *,
    owner_id,
    authorized_owner_id,
    agreement_id,
    verified_related,
    verified_impact,
    remaining_sessions,
    verified_source,
    all_routes_resolved=False,
    exact_duplicate=False,
    semantic_duplicate=False,
    correction_verified=False,
):
    """No evidence/amount is derived from model text. Unknown facts fail closed.

    ``correction_verified`` is the host's verified finding that this notice corrects or
    retracts an earlier one; the shared precheck then invalidates previous artifacts.
    """
    facts = {
        "owner_id": owner_id,
        "authorized_owner_id": authorized_owner_id,
        "agreement_id": agreement_id,
        "kind": "notice",
        "related": verified_related,
        "all_routes_resolved": all_routes_resolved,
        "exact_duplicate": exact_duplicate,
        "semantic_duplicate": semantic_duplicate,
        "correction_verified": correction_verified,
    }
    blocked = precheck(facts)
    if blocked:
        return blocked
    if verified_related is not True:
        return Plan("HOLD", "agreement_unconfirmed", ("관련 약속을 확인해 주세요.",))
    if verified_source is not True:
        return Plan("HOLD", "missing_notice_source", ("원문 공지를 확인해 주세요.",))
    if remaining_sessions is None:
        return Plan("HOLD", "missing_contract_info", ("남은 이용 횟수를 확인해 주세요.",))
    if type(remaining_sessions) is not int or remaining_sessions < 0:
        raise ValueError("invalid verified remaining sessions")
    if remaining_sessions == 0:
        return Plan("SILENT", "no_remaining_sessions")
    return None


def evaluate_notice_candidate(
    candidate,
    *,
    goal=None,
    goal_confirmed=False,
    event_in_doubt=False,
    previous_artifact=False,
    **verified,
):
    """Apply only the validated candidate after the server-side checks.

    ``event_in_doubt`` comes from the deterministic guard on the notice text (denied,
    retracted or postponed event). ``previous_artifact`` is the host's verified record
    that an earlier notice for this agreement already produced a draft or approval;
    a notice that puts the event in doubt then invalidates it instead of leaving a
    stale request approvable.
    """
    blocked = precheck_notice(**verified)
    if blocked is not None:
        return blocked
    if previous_artifact is True and event_in_doubt is True:
        return Plan(
            "HOLD",
            "impact_unknown",
            ("이전 공지가 철회되거나 바뀌었는지 확인해 주세요.",),
            invalidate_previous=True,
        )
    verified_impact = verified["verified_impact"]
    category = candidate.category
    if category == "uncertain":
        return Plan("HOLD", "impact_unknown", ("공지 내용을 확인해 주세요.",))
    if category == "temporary_closure":
        if verified_impact is True:
            return Plan("ACTION", "suspension_affects_agreement")
        if verified_impact is False:
            return Plan("SILENT", "short_suspension_no_impact")
        return Plan("HOLD", "impact_unknown", ("예약과 이용 기한을 확인해 주세요.",))
    if category == "closure":
        if verified_impact is True:
            return Plan("ACTION", "closure_with_remaining")
        return Plan("HOLD", "impact_unknown", ("이용권 영향을 확인해 주세요.",))
    if category == "succession":
        if verified_impact is not True:
            return Plan("HOLD", "impact_unknown", ("승계 조건을 확인해 주세요.",))
        recommendation = (
            {"continue_using": "continuation_terms", "want_to_end": "refund_review"}.get(goal)
            if goal_confirmed
            else None
        )
        return Plan("ACTION", "succession_notice", recommendation=recommendation)
    if category == "unrelated" and verified_impact is False:
        return Plan("SILENT", "not_relevant")
    return Plan("HOLD", "impact_unknown", ("공지 종류와 실제 영향을 확인해 주세요.",))
