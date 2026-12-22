"""추천·선호 보완 (03-08 가족·지인 차용 관계 톤 · 03-10 추천 끄기)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.approval.store import now as _now

RELATION = "loan_relation"
RECOMMENDATION_SETTING = "recommendation_setting"

# ---------------------------------------------------------------- 03-08 관계 톤

RELATIONS = ("family", "friend", "acquaintance", "colleague", "other", "unknown")
RELATION_LABEL = {
    "family": "가족",
    "friend": "친구",
    "acquaintance": "지인",
    "colleague": "동료·업무 관계",
    "other": "그 밖의 관계",
    "unknown": "관계 미확인",
}
RELATION_GUIDANCE = {
    "family": "가족에게는 압박·협박으로 읽힐 말을 피하고, 편할 때 이야기하도록 담백하게",
    "friend": "친구에게는 짧고 가볍게, 다그치지 않게",
    "acquaintance": "지인에게는 정중한 존댓말로 사실만",
    "colleague": "동료에게는 업무 일정 안내처럼 간결하게",
    "other": "관계를 특정하지 않고 기본 말투를 써요",
    "unknown": "관계를 모르면 추측하지 않고 기본 말투를 써요",
}

# 기본 말투 문구는 기존 차용 안내(_reminder)와 같은 결
DEFAULT_TONE_PHRASES = {
    "warm": "잘 지내지? {when}이 이야기했던 날이라 가볍게 남겨. 남은 {left:,}원은 편할 때 알려 줘.",
    "plain": "{day} 상환일 안내예요. 남은 금액은 {left:,}원이에요.",
    "coordinating": "{when}이 상환일이야. 남은 {left:,}원, 그날 괜찮을지 다른 날이 편할지 알려 줘.",
}

RELATION_PHRASES: dict[str, dict[str, str]] = {
    "family": {
        "warm": (
            "바쁜 거 알지만 혹시 기억하고 있을까 해서 남겨. "
            "{when} 이야기했던 거, 편할 때 말해 줘. 남은 {left:,}원이야."
        ),
        "plain": "{day} 이야기했던 날이야. 남은 {left:,}원, 편할 때 알려 줘.",
        "coordinating": (
            "{when}이 이야기했던 날인데, 그때가 편할지 다른 날이 좋을지 알려 줘. "
            "남은 {left:,}원이야."
        ),
    },
    "friend": {
        "warm": "안녕! {when}에 갚기로 한 거 생각나서 남겨. 남은 {left:,}원, 편할 때 말해 줘.",
        "plain": "{day} 상환일이야. 남은 {left:,}원.",
        "coordinating": (
            "{when}에 갚기로 했는데 그날 괜찮아? 다른 날이 편하면 알려 줘. 남은 {left:,}원."
        ),
    },
    "acquaintance": {
        "warm": (
            "안녕하세요, 바쁘실 텐데 혹시 기억하고 계실까 해서 연락드려요. "
            "{when} 약속하신 날 안내드려요. 남은 금액은 {left:,}원입니다."
        ),
        "plain": "안녕하세요. {day} 상환 일정 안내드려요. 남은 금액은 {left:,}원입니다.",
        "coordinating": (
            "안녕하세요. {when}이 상환일인데 다른 날이 편하실지 여쭙니다. "
            "남은 금액은 {left:,}원입니다."
        ),
    },
    "colleague": {
        "warm": (
            "안녕하세요, 바쁘신 중에 죄송합니다. "
            "{when} 이야기했던 건 안내드려요. 남은 금액은 {left:,}원입니다."
        ),
        "plain": "{day} 상환 일정 안내드립니다. 남은 금액은 {left:,}원입니다.",
        "coordinating": (
            "{when} 상환일정인데 일정 조정이 필요하시면 알려 주세요. 남은 금액은 {left:,}원입니다."
        ),
    },
}
# 관계가 있는 경우에도 쓰지 않는 말 (협박으로 읽히지 않게)
BANNED_INTIMIDATION = ("고소", "소송", "신고", "내용증명", "법적 조치", "가압류")


class RelationError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def set_relation(store, loan_id: str, relation: str) -> dict[str, Any]:
    from app.loans import service as loans

    try:
        loans.get_loan(store, loan_id)
    except loans.LoanError as e:
        raise RelationError(e.status, "loan_not_found", "차용 약속을 찾지 못했어요") from e
    rel = (relation or "").strip().lower()
    if rel not in RELATIONS:
        raise RelationError(422, "invalid_relation", f"관계 값이 올바르지 않아요: {relation}")
    body = {"loan_id": loan_id, "relation": rel, "updated_at": _now().isoformat()}
    with store.lock:
        store.put_doc(RELATION, loan_id, body)
    return get_relation(store, loan_id)


def get_relation(store, loan_id: str) -> dict[str, Any]:
    hit = store.get_doc(RELATION, loan_id)
    if hit is None:
        return {
            "loan_id": loan_id,
            "relation": None,
            "relation_known": False,
            "label": None,
            "updated_at": None,
        }
    rel = hit[1].get("relation")
    return {
        "loan_id": loan_id,
        "relation": rel,
        "relation_known": rel in RELATIONS and rel not in ("unknown", "other"),
        "label": RELATION_LABEL.get(rel),
        "updated_at": hit[1].get("updated_at"),
    }


def _when_text(loan, today: date | None) -> tuple[str, str]:
    if loan.due_on is None:
        return "약속한 날", "약속한 날"
    day = f"{loan.due_on.month}월 {loan.due_on.day}일"
    if today is None:
        return day, day
    diff = (loan.due_on - today).days
    if diff == 0:
        return "오늘", day
    if diff > 0:
        return f"{day}({diff}일 뒤)", day
    return f"{day}({-diff}일 지남)", day


def _base_tone(store, loan_id: str, tone: str | None) -> str:
    if tone:
        return tone
    from app.loans import service as loans
    from app.personal import service as personal

    pref = loans.get_pref(store, loan_id)
    if pref is not None and pref.tone is not None:
        return str(getattr(pref.tone, "value", pref.tone))
    profile = personal.get_profile(store)
    default = profile.get("default_tone")
    return str(default) if default else "plain"


def tone_preview(
    store, loan_id: str, *, tone: str | None = None, today: date | None = None
) -> dict[str, Any]:
    """관계·말투에 맞는 상환 안내 문구 미리보기. 발송하지 않는다 (초안 미리보기)."""
    from app.loans import service as loans

    loan = loans.get_loan(store, loan_id)
    rel_info = get_relation(store, loan_id)
    rel = rel_info["relation"] or "unknown"
    base = _base_tone(store, loan_id, tone)
    if base not in DEFAULT_TONE_PHRASES:
        base = "plain"
    left = loans.balance(loan) or 0
    when, day = _when_text(loan, today)
    if rel in RELATION_PHRASES:
        text = RELATION_PHRASES[rel][base].format(when=when, day=day, left=left)
        rule = f"관계 '{RELATION_LABEL[rel]}' + 말투 '{base}' 문구를 써요"
    else:
        text = DEFAULT_TONE_PHRASES[base].format(when=when, day=day, left=left)
        rule = "관계 미확인·기타 → 기본 말투 문구를 써요 (관계를 추측하지 않음)"
    return {
        "loan_id": loan_id,
        "relation": rel,
        "relation_known": rel_info["relation_known"],
        "relation_label": RELATION_LABEL.get(rel),
        "base_tone": base,
        "tone_used": base,
        "rule": rule,
        "guidance": RELATION_GUIDANCE.get(rel, RELATION_GUIDANCE["unknown"]),
        "draft_lines": [text],
        "sent": False,
        "banned_words": list(BANNED_INTIMIDATION),
        "banned_words_absent": not any(w in text for w in BANNED_INTIMIDATION),
        "note": (
            "미리보기일 뿐이에요. 실제 발송은 기존 승인 경로"
            "(/api/loan-artifacts/{id}/approve)로만 해요"
        ),
    }


# ---------------------------------------------------------------- 03-10 추천 끄기


def recommendation_setting(store) -> dict[str, Any]:
    hit = store.get_doc(RECOMMENDATION_SETTING, "me")
    if hit is None:
        return {"enabled": True, "explicit": False, "updated_at": None}
    return {
        "enabled": bool(hit[1].get("enabled", True)),
        "explicit": True,
        "updated_at": hit[1].get("updated_at"),
    }


def set_recommendation_enabled(store, enabled: bool) -> dict[str, Any]:
    if not isinstance(enabled, bool):
        raise RelationError(422, "invalid_setting", "enabled는 true/false여야 해요")
    body = {"enabled": enabled, "updated_at": _now().isoformat()}
    with store.lock:
        store.put_doc(RECOMMENDATION_SETTING, "me", body)
    return recommendation_setting(store)


def recommendations_enabled(store) -> bool:
    return bool(recommendation_setting(store)["enabled"])


def filter_case(store, case):
    """추천을 끄면 사건의 추천만 숨긴다. 판단·경로·안전 알림은 그대로."""
    if recommendations_enabled(store) or getattr(case, "recommendation", None) is None:
        return case
    return case.model_copy(update={"recommendation": None})
