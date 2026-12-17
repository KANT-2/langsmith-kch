"""Proposed S09 graph patch for the pinned integration checkout only.

No changes to upstream branches. Unspecified or contradictory impact is HOLD.
The impact decision calls #20 verify_suspension_impact (verified facts only).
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
        # S09 (PM 12/17): impact comes only from verified facts (#20 personal_impact):
        # the official notice's own statement, contract, reservation and usage records
        # and the user's confirmation. #25 has no records or confirmation yet, so they
        # are passed as unknown; a model-extracted value is never used.
        from app.agents.personal_impact import verify_suspension_impact

        facts = verify_suspension_impact(
            notice_text=body, notice_is_official=st["cls"].is_official is True
        )
        if not st["cls"].is_official:
            decision, reason = Decision.HOLD, ReasonCode.MISSING_NOTICE_SOURCE
        elif facts.verified_impact is None:
            decision, reason = Decision.HOLD, ReasonCode.IMPACT_UNKNOWN
        elif facts.verified_impact:
            decision, reason = Decision.ACTION, ReasonCode.SUSPENSION_AFFECTS_AGREEMENT
        else:
            decision, reason = Decision.SILENT, ReasonCode.SHORT_SUSPENSION_NO_IMPACT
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
