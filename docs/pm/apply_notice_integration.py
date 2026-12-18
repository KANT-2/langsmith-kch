"""Proposed S09 graph patch for the pinned integration checkout only.

No changes to upstream branches. Unspecified or contradictory impact is HOLD.
The candidate calls #20 verify_suspension_impact and evaluate_notice_candidate.
The ACTION here is a review task, not a legally grounded request or send.
"""
from pathlib import Path


def replace(path, old, new):
    p = Path(path)
    source = p.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise RuntimeError(f"Unexpected upstream source: {path}")
    p.write_text(source.replace(old, new), encoding="utf-8")


replace(
    "backend/app/graph/notice_graph.py",
    '''        reasons = [ReasonCode.SHORT_SUSPENSION_NO_IMPACT, *correction]
        msg = "짧은 휴업이라 남은 횟수에 영향이 없어요"
        return _finish(d, st, Decision.SILENT, reasons, msg, **_common(st))''',
    '''        with d.store.lock:
            body = d.store.notices[st["notice_id"]].body
            agreement = d.store.passes[st["pass_id"]]
        from app.agents.personal_classifier import Candidate
        from app.agents.personal_impact import verify_suspension_impact
        from app.agents.personal_notice import evaluate_notice_candidate

        # The current graph has a session-scoped agreement, not a verified document
        # ingest path. Never infer its relevance solely from a guest-selected ID.
        related = _norm(agreement.business.name) in _norm(body) and (
            not agreement.business.branch or _norm(agreement.business.branch) in _norm(body)
        )
        if not related:
            return _finish(
                d, st, Decision.HOLD, [ReasonCode.IMPACT_UNKNOWN, *correction],
                "휴업 공지가 이 이용권에 해당하는지 먼저 확인해 주세요",
                checklist=["업체·지점과 예약 및 이용 기한 확인"], **_common(st),
            )
        source = st["cls"].is_official is True
        facts = verify_suspension_impact(notice_text=body, notice_is_official=source)
        remaining = (
            agreement.contract.total_sessions - agreement.usage.used_sessions
            if agreement.contract.total_sessions is not None
            and agreement.usage.used_sessions is not None
            else None
        )
        plan = evaluate_notice_candidate(
            Candidate(category="temporary_closure", rationale="notice graph suspension",
                      evidence_excerpt=body[:500]),
            owner_id=agreement.member.member_id,
            authorized_owner_id=agreement.member.member_id,
            agreement_id=agreement.pass_id,
            verified_related=True,
            verified_source=source,
            verified_impact=facts.verified_impact,
            remaining_sessions=remaining if remaining is not None and remaining >= 0 else None,
        )
        decision, reason = Decision(plan.decision), ReasonCode(plan.reason)
        return _finish(
            d, st, decision, [reason, *correction], "휴업 영향 확인",
            checklist=[] if decision == Decision.SILENT else ["예약 및 이용 기한 확인"],
            **_common(st),
        )''',
)
# Prior tests assumed unspecified impact was harmless; now fail closed.
replace(
    "backend/tests/test_flow.py",
    '("SILENT", ["short_suspension_no_impact"])',
    '("HOLD", ["impact_unknown"])',
)
