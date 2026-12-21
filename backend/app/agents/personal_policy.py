"""Pure Personal decision service; no persistence, model calls or external sending.

Inputs must come from server-authorized and verified facts; classification never
authorizes access or creates verified amounts. Outputs are plans, not writes.
"""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
TONES = {"warm": "가볍게 톡", "plain": "일정 확인", "coordinating": "편하게 조율"}
# 기획안 v1.4 09-2 말투 가이드: 사용자가 고른 값만 쓰고, 왜 그렇게 썼는지 한 줄로 보여 준다.
# 기분 · 성격 추정 문구는 만들지 않는다. 금액 · 날짜는 말투와 무관하게 그대로.
TONE_REASONS = {
    "warm": "다정하게를 골라서 재촉 표현을 빼고 안부로 시작했어요.",
    "plain": "담백하게를 골라서 용건과 날짜만 짧게 적었어요.",
    "coordinating": "조율하듯을 골라서 답하기 쉬운 선택지를 함께 넣었어요.",
}
TONE_DEFAULT_REASON = "기본으로 정해 둔 말투로 준비했어요. 이 약속만 다르게 고를 수도 있어요."
TONE_UNSET_REASON = "말투를 아직 고르지 않아 담백하게 준비했어요. 원하면 바꿀 수 있어요."
GOALS = {
    "continue_using": "continuation_terms",
    "want_to_end": "refund_review",
    "deadline_matters": "retain_due_on",
    "flexible": "review_amendment",
}


@dataclass(frozen=True)
class Plan:
    decision: Literal["ACTION", "HOLD", "SILENT"]
    reason: str
    checklist: tuple[str, ...] = ()
    recommendation: str | None = None
    artifact_kind: str | None = None
    options: tuple[str, ...] = ()
    invalidate_previous: bool = False
    tone_reason: str | None = None

    def as_dict(self):
        return asdict(self)


def _hold(reason, *checklist):
    return Plan("HOLD", reason, checklist)


def _silent(reason):
    return Plan("SILENT", reason)


def _action(reason, **kwargs):
    return Plan("ACTION", reason, **kwargs)


def cycle_key(owner, agreement, terms_version, due_on):
    return (owner, agreement, terms_version, due_on)


BOOLEAN_FACTS = frozenset(
    """
matching_uncertain order_uncertain older_than_latest correction_verified evidence_revoked
missing_evidence evidence_conflict exact_duplicate semantic_duplicate related
all_routes_resolved no_new_facts previously_handled impact_unknown no_impact fully_used
completed inactive reschedule_requested payment_check_required repayment_verified verified_impact
paid_claim_pending
""".split()
)


def validate_facts(facts):
    if not isinstance(facts, dict):
        raise TypeError("facts must be a mapping")
    for key in BOOLEAN_FACTS & facts.keys():
        if facts[key] is not None and type(facts[key]) is not bool:
            raise ValueError("invalid boolean fact: " + key)
    pref = facts.get("preference", {})
    if not isinstance(pref, dict):
        raise ValueError("invalid preference")
    for key in ("confirmed", "reminder_enabled", "conflict"):
        if key in pref and pref[key] is not None and type(pref[key]) is not bool:
            raise ValueError("invalid preference: " + key)


def precheck(facts: dict) -> Plan | None:
    """Evaluate normalized trusted facts. Missing authorization is an error."""
    validate_facts(facts)
    owner = facts.get("owner_id")
    if not owner or facts.get("authorized_owner_id") != owner:
        raise PermissionError("owner mismatch")
    if not facts.get("agreement_id"):
        return _hold("agreement_unconfirmed", "어떤 약속인지 확인해 주세요.")
    kind = facts.get("kind")
    if kind not in {"notice", "loan_message", "loan_response", "deadline", "repayment"}:
        raise ValueError("unknown event kind")
    if facts.get("matching_uncertain"):
        return _hold("agreement_unconfirmed", "어떤 약속인지 확인해 주세요.")
    if facts.get("exact_duplicate"):
        return _silent("duplicate_event")
    if facts.get("semantic_duplicate") and not facts.get("correction_verified"):
        return _silent("semantic_duplicate")
    if facts.get("order_uncertain"):
        return _hold("event_order_uncertain", "소식의 발생 순서를 확인해 주세요.")
    if facts.get("older_than_latest"):
        return _silent("newer_event_exists")
    if facts.get("correction_verified"):
        if facts.get("evidence_revoked"):
            return Plan(
                "HOLD",
                "evidence_conflict",
                ("취소된 증빙을 다시 확인해 주세요.",),
                invalidate_previous=True,
            )
        if facts.get("missing_evidence") or facts.get("evidence_conflict"):
            return Plan(
                "HOLD",
                "evidence_conflict",
                ("정정 증빙을 확인해 주세요.",),
                invalidate_previous=True,
            )
        return _action("correction_received", invalidate_previous=True)
    if facts.get("related") is False:
        return _silent("unrelated_event")
    if kind == "notice" and facts.get("all_routes_resolved"):
        return _silent("all_routes_resolved")
    if facts.get("no_new_facts") and facts.get("previously_handled"):
        return _silent("no_new_facts")
    if facts.get("impact_unknown"):
        return _hold("impact_unknown", "예약이나 약속에 영향이 있는지 확인해 주세요.")
    if facts.get("missing_evidence"):
        return _hold("evidence_conflict", "필수 증빙을 확인해 주세요.")
    return None


def repayment_balance_plan(balance, *, eligible=False, previously_completed=False):
    """Shared handling of verified balances; zero alone is never completion."""
    if type(balance) is not int or balance < 0:
        return _hold("evidence_conflict", "상환 잔액을 확인해 주세요.")
    if balance > 0:
        if previously_completed:
            return Plan(
                "HOLD",
                "evidence_conflict",
                ("상환 증빙을 확인해 주세요.",),
                invalidate_previous=True,
            )
        return _action("partial_repayment")
    if eligible:
        return _silent("already_completed") if previously_completed else _action("fully_repaid")
    return Plan(
        "HOLD",
        "waiting_other_confirmation",
        ("양측 확인 기록을 확인해 주세요.",),
        invalidate_previous=previously_completed,
    )


def tone_choice(preference: dict, facts: dict) -> tuple[str, str]:
    """Tone recommendation policy (v1.4 09-2): agreement tone > confirmed default > plain."""
    if preference.get("tone"):
        tone, reason = preference["tone"], TONE_REASONS.get(preference["tone"])
    elif facts.get("confirmed_default_tone"):
        tone, reason = facts["confirmed_default_tone"], TONE_DEFAULT_REASON
    else:
        tone, reason = "plain", TONE_UNSET_REASON
    if tone not in TONES:
        raise ValueError("invalid tone")
    return tone, reason


def evaluate(facts: dict) -> Plan:
    blocked = precheck(facts)
    if blocked is not None:
        return blocked
    kind = facts["kind"]
    preference = facts.get("preference", {})
    if preference.get("conflict") is True or preference.get("confirmed") is not True:
        preference = {}
    goal = preference.get("goal")
    if kind == "notice":
        if facts.get("no_impact") or facts.get("fully_used"):
            return _silent("no_impact")
        if facts.get("verified_impact") is not True:
            return _hold("impact_unknown", "약속에 실제 영향이 있는지 확인해 주세요.")
        return _hold("citation_not_verified", "공지 분류와 근거 검증을 완료해 주세요.")
    if facts.get("completed"):
        if kind == "repayment":
            balance = facts.get("verified_balance")
            contradictory = (
                facts.get("repayment_verified") is True and type(balance) is int and balance > 0
            )
            if facts.get("evidence_conflict") is True or contradictory:
                return Plan(
                    "HOLD",
                    "evidence_conflict",
                    ("상환 증빙을 다시 확인해 주세요.",),
                    invalidate_previous=True,
                )
        return _silent("already_completed")
    if facts.get("inactive"):
        return _silent("inactive_agreement")
    if kind == "loan_response":
        choice = facts.get("choice")
        if choice == "planned":
            return _silent("already_responded")
        if choice == "paid_claim":
            return _hold("paid_claim_unverified", "입금 증빙을 확인해 주세요.")
        if choice == "reschedule":
            return _action(
                "reschedule_requested", recommendation=GOALS.get(goal), artifact_kind="reply"
            )
        raise ValueError("unknown response choice")
    if kind == "loan_message" and facts.get("reschedule_requested"):
        return _action(
            "reschedule_requested", recommendation=GOALS.get(goal), artifact_kind="reply"
        )
    principal = facts.get("principal")
    if type(principal) is not int or principal <= 0 or not facts.get("due_on"):
        return _hold("missing_terms", "원금과 상환일을 확인해 주세요.")
    try:
        date.fromisoformat(facts["due_on"])
    except (TypeError, ValueError):
        return _hold("missing_terms", "상환일을 확인해 주세요.")
    if facts.get("interest_kind") not in {"none_explicit", "agreed"} or not facts.get(
        "interest_basis"
    ):
        return _hold("interest_unknown", "이자 약정과 근거를 확인해 주세요.")
    if facts.get("evidence_conflict"):
        return _hold("evidence_conflict", "상환 금액과 증빙을 비교해 주세요.")
    if kind == "deadline":
        payment_check = facts.get("payment_check_required") is True
        if preference.get("reminder_enabled") is not True and not payment_check:
            return _silent("reminder_off")
        if type(facts.get("terms_version")) is not int or facts["terms_version"] < 1:
            return _hold("missing_terms", "현재 약속 버전을 확인해 주세요.")
        key = cycle_key(
            facts["owner_id"], facts["agreement_id"], facts["terms_version"], facts["due_on"]
        )
        if payment_check and facts.get("paid_claim_pending") is True:
            # S14-E2: 상대가 '갚았다'고만 하고 증빙이 없는 채 상환일이 됨. 연체로 단정하지 않고,
            # 이미 보낸 알림(sent)이 있어도 조용히 넘기지 않는다. 요청서·발송은 만들지 않는다
            return _hold(
                "paid_claim_unverified",
                "상대가 갚았다고 했지만 증빙이 아직 없어요. 입금 내역을 확인해 주세요.",
            )
        if key in map(tuple, facts.get("declined_cycles", [])):
            return _silent("declined_this_cycle")
        if key in map(tuple, facts.get("responded_cycles", [])):
            return _silent("already_responded")
        if key in map(tuple, facts.get("sent_cycles", [])):
            return _silent("duplicate_event")
        if payment_check:
            return _hold("payment_check_required", "입금 증빙을 확인해 주세요.")
        try:
            timestamp = datetime.fromisoformat(facts["as_of"])
            if timestamp.utcoffset() is None:
                raise ValueError("timezone required")
        except (KeyError, ValueError, TypeError):
            return _hold("event_order_uncertain", "현재 시점을 확인해 주세요.")
        days = preference.get("reminder_days")
        if type(days) is not int or days not in {0, 3}:
            raise ValueError("invalid reminder days")
        remaining = (date.fromisoformat(facts["due_on"]) - timestamp.astimezone(KST).date()).days
        if remaining < 0:
            # After the due date no automatic reminder is sent; the D0 payment check
            # (HOLD) is where an unpaid balance surfaces. Never a late "D-3" message.
            return _silent("deadline_passed")
        if facts.get("trigger_offset", days) != days:
            return _silent("not_deadline_yet")
        if remaining != days:
            return _silent("not_deadline_yet")
        tone, tone_reason = tone_choice(preference, facts)
        return _action(
            "deadline_reminder_due",
            recommendation=TONES[tone],
            artifact_kind="reminder",
            options=tuple(TONES.values()),
            tone_reason=tone_reason,
        )
    if kind == "repayment":
        if not facts.get("repayment_verified"):
            return _hold("paid_claim_unverified", "상환 증빙을 확인해 주세요.")
        return repayment_balance_plan(facts.get("verified_balance"))
    return _action("new_agreement_candidate", artifact_kind="loan_doc")
