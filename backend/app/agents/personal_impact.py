"""S09 (PM 12/17): does a temporary suspension affect the agreement?

Decided on the host from the official notice's own text, the contract, reservation and
usage records and the user's confirmation. No model is involved, and a value a model
extracted or proposed is never accepted here (the function takes no such input).

Rules, in order:
1. An explicit user confirmation wins (source ``user_confirmation``).
2. Host records can only show an impact: reservations inside the suspension period
   (``reservation_records``), usage blocked (``usage_records``), a pass that expires
   inside the period (``contract``). A record without such a finding proves nothing.
3. An official notice's own statement, read by fixed phrases: "영향 없습니다", "그대로
   유지/이용 가능" about reservations or the use period -> False; "예약 취소 … 확정",
   "이용 기한 단축 … 확정", "기간 연장 없이" -> True. An impact sentence that is still
   open ("아직 정해지지", "미정", "확정되지 않", "검토 중", "예정") makes the notice
   say nothing. A non-official notice contributes nothing.
4. Sources that disagree -> None with ``conflict`` True. Nothing -> None.

The phrases are synthetic rules for the v1.4 scenarios, not a general reading of
Korean notices: anything they do not match stays unknown (HOLD), never a guess.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ImpactFacts:
    verified_impact: bool | None
    sources: tuple[str, ...] = ()
    conflict: bool = False


# Sentences about the agreement itself: reservations, use period, the pass.
_ABOUT_AGREEMENT = re.compile(
    r"예약|이용\s*(?:기한|기간)|유효\s*기간|기간\s*연장|이용권|회원권|수강권|영향"
)
_UNSETTLED = re.compile(r"아직\s*정해지지|미정|확정되지\s*않|검토\s*중|예정")
_NO_IMPACT = re.compile(
    r"영향(?:이|은|을)?\s*(?:없습니다|없어요|없음|없다)"
    r"|그대로\s*(?:유지|이용\s*(?:가능|하실\s*수))"
)
_IMPACT = re.compile(
    r"예약\s*(?:이|은)?\s*(?:전부|모두)?\s*취소\S*(?:\s*\S+){0,6}?\s*확정(?!되지)"
    r"|이용\s*(?:기한|기간)\s*(?:이|은)?\s*단축\S*(?:\s*\S+){0,6}?\s*확정(?!되지)"
    r"|기간\s*연장\s*없이"
)


def _sentences(text: str):
    return [s.strip() for s in re.split(r"[.!?\n;]", text) if s.strip()]


def read_official_notice(text: str) -> bool | None:
    """What the notice itself states about the agreement, by fixed phrases only."""
    if not isinstance(text, str):
        return None
    found = set()
    for sentence in _sentences(text):
        if not _ABOUT_AGREEMENT.search(sentence):
            continue
        if _UNSETTLED.search(sentence):
            return None  # the notice itself says the impact is still open
        if _IMPACT.search(sentence):
            found.add(True)
        elif _NO_IMPACT.search(sentence):
            found.add(False)
    return found.pop() if len(found) == 1 else None


def verify_suspension_impact(
    *,
    notice_text: str,
    notice_is_official: bool,
    reservations_in_period: int | None = None,
    usage_blocked: bool | None = None,
    expires_within_period: bool | None = None,
    user_confirmed: bool | None = None,
) -> ImpactFacts:
    """Host-side verified impact for ``evaluate_notice_candidate(verified_impact=...)``."""
    if user_confirmed is not None and type(user_confirmed) is not bool:
        raise ValueError("invalid user confirmation")
    if reservations_in_period is not None and (
        type(reservations_in_period) is not int or reservations_in_period < 0
    ):
        raise ValueError("invalid reservation count")
    for value in (usage_blocked, expires_within_period, notice_is_official):
        if value is not None and type(value) is not bool:
            raise ValueError("invalid record flag")
    if user_confirmed is not None:
        return ImpactFacts(user_confirmed, ("user_confirmation",))

    findings: list[tuple[str, bool]] = []
    if reservations_in_period is not None and reservations_in_period > 0:
        findings.append(("reservation_records", True))
    if usage_blocked is True:
        findings.append(("usage_records", True))
    if expires_within_period is True:
        findings.append(("contract", True))
    if notice_is_official is True:
        stated = read_official_notice(notice_text)
        if stated is not None:
            findings.append(("official_notice", stated))

    if not findings:
        return ImpactFacts(None)
    sources = tuple(source for source, _ in findings)
    values = {value for _, value in findings}
    if len(values) > 1:
        return ImpactFacts(None, sources, conflict=True)
    return ImpactFacts(values.pop(), sources)
