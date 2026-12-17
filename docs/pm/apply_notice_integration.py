"""Proposed S09 graph patch for the pinned integration checkout only.

No changes to upstream branches. Unspecified or contradictory impact is HOLD.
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
        negative = bool(re.search(r"영향(?:이)?\\s*(?:없습니다|없어요|없음)", body))
        positive = bool(re.search(r"(?:예약\\s*취소|이용\\s*기한\\s*단축).*?확정", body))
        uncertain = any(word in body for word in ("미정", "아직", "불명확", "예정", "가능성", "미확정", "확정되지", "확정되지 않"))
        if not st["cls"].is_official:
            decision, reason = Decision.HOLD, ReasonCode.MISSING_NOTICE_SOURCE
        elif uncertain or negative == positive:
            decision, reason = Decision.HOLD, ReasonCode.IMPACT_UNKNOWN
        elif positive:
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
replace(
    "backend/tests/test_graph.py",
    '("SILENT", ["short_suspension_no_impact"])',
    '("HOLD", ["impact_unknown"])',
)
