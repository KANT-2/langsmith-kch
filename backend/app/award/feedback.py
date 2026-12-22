"""P0-06 결과 기반 개인화 개선 (#101 호환 어댑터).

기록·거절 쿨다운 사다리·개인화 중단/복구·현재 사실 우선·기억 수정/삭제 같은 판단과 저장은
v15.feedback(단일 규칙: recommendation_feedback·personalization_setting 문서)이 맡는다.
이 모듈은 #101 화면 계약(추천 키 억제 목록·요약·설정 응답 모양)으로 변환만 한다.

- 추천·경로·요청서·다음 행동에 대한 사용자 피드백(수락·거절·수정)을 세션 저장소에 기록한다.
- 거절·수정된 추천은 같은 이용권에서 반복해 권하지 않는다 (실패 추천 반복 방지).
- 기억 수정·삭제는 기존 /api/memories 경로를 그대로 쓰고, 개인화 설정은 v15와 같은 문서다.
- 개인화는 '추천 문구·순서'에만 적용된다. 사건 판단·금액·경로 같은 사실 계산은 바꾸지 않는다.
- 모델 재학습·무제한 자율 학습이 아니다. 저장된 피드백 규칙만 다시 읽는다.
"""

from __future__ import annotations

from typing import Any

from app.approval.store import new_id
from app.approval.store import now as kst_now
from app.v15 import feedback as v15fb

FEEDBACK = v15fb.FEEDBACK  # recommendation_feedback (v15와 같은 저장소)
SETTING = v15fb.SETTING  # personalization_setting (v15와 같은 저장소)

TARGET_KINDS = ("recommendation", "route", "draft", "step", "deadline_action", "reply_action")
ACTIONS = ("accepted", "rejected", "edited")
KEY_PREFIXES = ("recommendation", "route", "topic", "deadline", "reply", "step", "action")

# 추천 키 접두어 → v15 쿨다운 지문에 쓰는 kind (같은 종류의 추천은 함께 지켜진다)
_PREFIX_TO_KIND = {
    "deadline": "deadline_action",
    "reply": "reply_action",
}

SETTING_NOTE = (
    "개인화를 끄면 추천 문구·순서에 피드백을 쓰지 않아요. 확정된 사실·판단·안전 알림은 끄지 않아요."
)


class FeedbackError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def setting(store) -> dict[str, Any]:
    """#101 개인화 설정 응답 — v15 personalization_setting 문서를 그대로 읽는다."""
    cur = v15fb.personalization_setting(store)
    return {
        "enabled": bool(cur.get("enabled", True)),
        "explicit": cur.get("updated_at") is not None,
        "updated_at": cur.get("updated_at"),
        "scope": "recommendations_only",
        "note": SETTING_NOTE,
    }


def set_enabled(store, enabled: Any) -> dict[str, Any]:
    if not isinstance(enabled, bool):
        raise FeedbackError(422, "invalid_setting", "enabled는 true/false여야 해요")
    v15fb.set_personalization(store, enabled)
    return setting(store)


def _normalize_key(body: dict[str, Any]) -> str | None:
    key = body.get("recommendation_key")
    if key:
        key = str(key).strip()
        if len(key) > 120:
            raise FeedbackError(422, "invalid_key", "recommendation_key가 너무 길어요")
        if ":" not in key:
            raise FeedbackError(422, "invalid_key", "recommendation_key는 '종류:값' 형식이에요")
        prefix = key.split(":", 1)[0]
        if prefix not in KEY_PREFIXES:
            raise FeedbackError(422, "invalid_key", f"알 수 없는 추천 종류예요: {prefix}")
        return key
    kind = str(body.get("target_kind") or "")
    target_id = str(body.get("target_id") or "")
    if kind == "route" and target_id:
        return f"route:{target_id}"
    if kind == "deadline_action" and target_id:
        return f"deadline:{target_id}"
    if kind == "reply_action" and target_id:
        return f"reply:{target_id}"
    if kind == "step" and target_id:
        return f"step:{target_id}"
    return None


def _canonical_kind(key: str | None, target_kind: str) -> str:
    if key:
        prefix = key.split(":", 1)[0]
        return _PREFIX_TO_KIND.get(prefix, prefix)
    return target_kind or "deadline_action"


def _award_item(event: dict[str, Any], doc: dict[str, Any], doc_id: str) -> dict[str, Any] | None:
    """v15 기록의 한 이벤트 → #101 피드백 항목. #101 메타가 없는 v15 기록은 건너뛴다."""
    extra = event.get("extra")
    if not isinstance(extra, dict) or not extra.get("target_kind"):
        return None
    return {
        "feedback_id": extra.get("feedback_id") or doc_id,
        "target_kind": extra.get("target_kind"),
        "target_id": extra.get("target_id"),
        "recommendation_key": extra.get("recommendation_key"),
        "action": event.get("action"),
        "reason": event.get("note"),
        "edited_fields": extra.get("edited_fields"),
        "pass_id": doc.get("pass_id"),
        "case_id": extra.get("case_id"),
        "goal_id": extra.get("goal_id"),
        "created_at": extra.get("created_at") or event.get("at"),
        "applied_for_personalization": bool(extra.get("applied_for_personalization", True)),
        "source": extra.get("source") or "user_feedback",
    }


def record(store, body: dict[str, Any]) -> dict[str, Any]:
    target_kind = str(body.get("target_kind") or "")
    if target_kind not in TARGET_KINDS:
        raise FeedbackError(422, "invalid_target", "target_kind 값이 올바르지 않아요")
    action = str(body.get("action") or "")
    if action not in ACTIONS:
        raise FeedbackError(422, "invalid_action", "action은 accepted·rejected·edited 중 하나예요")
    target_id = str(body.get("target_id") or "").strip()[:200] or None
    key = _normalize_key(body)
    if target_kind != "recommendation" and not target_id and not key:
        raise FeedbackError(422, "target_required", "target_id 또는 recommendation_key가 필요해요")
    reason = str(body.get("reason") or "").strip()[:300] or None
    edited_fields = body.get("edited_fields")
    if edited_fields is not None and not isinstance(edited_fields, (list, dict)):
        raise FeedbackError(422, "invalid_edited_fields", "edited_fields는 목록이나 객체여야 해요")
    if action == "edited" and not edited_fields:
        raise FeedbackError(
            422, "edited_fields_required", "수정 피드백은 무엇을 바꿨는지(edited_fields)가 필요해요"
        )
    if action == "rejected" and not reason and not key and not target_id:
        raise FeedbackError(422, "reason_required", "거절 이유나 대상이 필요해요")

    # 대상이 실제로 이 세션에 있는지 확인 (다른 세션 데이터는 404로만 보임)
    for kind_field, getter in (
        ("case_id", store.get_case),
        ("pass_id", store.get_pass),
        ("draft_id", store.get_draft),
    ):
        ref = body.get(kind_field)
        if ref and getter(str(ref)) is None:
            raise FeedbackError(
                404, f"{kind_field}_not_found", f"{kind_field} 대상을 찾지 못했어요"
            )

    at = kst_now().astimezone(kst_now().tzinfo)
    pass_id = body.get("pass_id") or "global"
    if body.get("case_id"):
        case = store.get_case(str(body["case_id"]))
        if case is not None and not body.get("pass_id"):
            pass_id = case.pass_id
    feedback_id = new_id("fb")
    # 같은 이용권·같은 추천 키는 같은 v15 기록에 이력을 쌓는다 (v15 거절 사다리 단일 규칙)
    doc_id = f"award:{pass_id}:{key}" if key else feedback_id
    if action == "edited":
        if isinstance(edited_fields, list):
            edited_value = reason or ", ".join(str(x) for x in edited_fields) or "수정"
        elif isinstance(edited_fields, dict):
            edited_value = reason or ", ".join(str(k) for k in edited_fields) or "수정"
        else:  # pragma: no cover
            edited_value = reason or "수정"
    else:
        edited_value = None

    current = setting(store)
    extra = {
        "feedback_id": feedback_id,
        "target_kind": target_kind,
        "target_id": target_id,
        "recommendation_key": key,
        "edited_fields": edited_fields,
        "case_id": body.get("case_id"),
        "goal_id": body.get("goal_id"),
        "source": "user_feedback",
        "applied_for_personalization": bool(current["enabled"]),
        "created_at": at.isoformat(),
    }
    try:
        v15fb.record_feedback(
            store,
            recommendation_id=doc_id,
            pass_id=pass_id,
            kind=_canonical_kind(key, target_kind),
            action=action,
            edited_value=edited_value,
            note=reason,
            at=at,
            extra=extra,
        )
    except v15fb.FeedbackError as e:
        raise FeedbackError(e.status, e.code, e.detail) from e
    return {
        "feedback_id": feedback_id,
        "target_kind": target_kind,
        "target_id": target_id,
        "recommendation_key": key,
        "action": action,
        "reason": reason,
        "edited_fields": edited_fields,
        "pass_id": body.get("pass_id"),
        "case_id": body.get("case_id"),
        "goal_id": body.get("goal_id"),
        "created_at": extra["created_at"],
        "applied_for_personalization": extra["applied_for_personalization"],
        "source": "user_feedback",
    }


def list_feedback(store) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for doc_id, _v, doc in store.list_docs(FEEDBACK):
        for event in doc.get("history") or []:
            item = _award_item(event, doc, doc_id)
            if item is not None:
                rows.append(item)
    return sorted(rows, key=lambda r: r.get("created_at") or "", reverse=True)


def _failed_draft_keys(store, pass_id: str | None) -> list[dict[str, Any]]:
    """요청서 거절(실패 결과)도 같은 경로 추천을 반복하지 않는 근거로 쓴다."""
    out: list[dict[str, Any]] = []
    for case in store.list_cases(pass_id):
        for d in store.drafts_of(case):
            if d.status.value == "rejected":
                out.append(
                    {
                        "recommendation_key": f"route:{d.route.value}",
                        "pass_id": case.pass_id,
                        "case_id": case.case_id,
                        "last_at": d.created_at.isoformat(),
                        "source": "rejected_draft",
                        "actions": ["rejected"],
                        "count": 1,
                    }
                )
    return out


def suppressed(store, *, pass_id: str | None = None) -> dict[str, Any]:
    """다시 권하지 말아야 할 추천 키 (#101 계약: 거절·수정은 반복해 권하지 않는다)."""
    current = setting(store)
    if not current["enabled"]:
        return {
            "enabled": False,
            "items": [],
            "note": "개인화가 꺼져 있어 피드백을 추천에 적용하지 않아요",
        }
    grouped: dict[str, dict[str, Any]] = {}
    for _doc_id, _v, doc in store.list_docs(FEEDBACK):
        if pass_id and doc.get("pass_id") not in (None, pass_id, "global"):
            continue
        for event in doc.get("history") or []:
            if event.get("action") not in ("rejected", "edited"):
                continue
            extra = event.get("extra") if isinstance(event.get("extra"), dict) else {}
            key = extra.get("recommendation_key")
            if not key:
                continue
            row = grouped.setdefault(
                key,
                {
                    "recommendation_key": key,
                    "count": 0,
                    "last_at": None,
                    "actions": [],
                    "source": "user_feedback",
                    "pass_id": doc.get("pass_id"),
                    "reasons": [],
                },
            )
            row["count"] += 1
            row["last_at"] = max(row["last_at"] or "", event.get("at") or "")
            if event["action"] not in row["actions"]:
                row["actions"].append(event["action"])
            note = event.get("note")
            if note and note not in row["reasons"]:
                row["reasons"].append(note)
    for row in _failed_draft_keys(store, pass_id):
        if pass_id and row["pass_id"] != pass_id:
            continue
        key = row["recommendation_key"]
        if key in grouped:
            grouped[key]["count"] += 1
            grouped[key]["actions"] = sorted(set(grouped[key]["actions"]) | {"rejected"})
            grouped[key]["source"] = "user_feedback+rejected_draft"
        else:
            grouped[key] = {k: v for k, v in row.items() if k != "pass_id"}
    items = sorted(grouped.values(), key=lambda r: r.get("last_at") or "", reverse=True)
    return {
        "enabled": True,
        "items": items,
        "note": (
            "거절·수정한 추천은 같은 조건에서 다시 권하지 않아요. "
            "판단·금액·경로 같은 사실 계산은 바꾸지 않아요."
        ),
    }


def candidates(store, pass_id: str) -> list[dict[str, Any]]:
    """이 이용권에서 추천할 수 있는 항목(사실 기반)과 억제 여부."""
    from app.award import contract_terms
    from app.award import deadlines as deadline_mod
    from app.award import replies as reply_mod
    from app.v15 import contract_ops as cops

    p = store.get_pass(pass_id)
    if p is None:
        raise KeyError(pass_id)
    rows: list[dict[str, Any]] = []
    # 계약 조항에서 찾은 주제 (v15 조항 분류 단일 규칙)
    clauses = cops._pass_clauses(store, p)
    topics = contract_terms.extract_topics(clauses)
    for topic, items in topics.items():
        if items:
            rows.append(
                {
                    "key": f"topic:{topic}",
                    "kind": "recommendation",
                    "label": f"계약서 '{contract_terms.TOPIC_LABEL[topic]}' 조항을 확인해 보세요",
                    "basis": f"계약 조항 {items[0]['clause_id']}",
                    "pass_id": pass_id,
                }
            )
    # 다가오는 기한 (v15 기한 계산 단일 규칙 위의 #101 어댑터)
    for d in deadline_mod.compute_deadlines(store, p):
        if d["status"] in ("today", "due_soon", "upcoming"):
            rows.append(
                {
                    "key": f"deadline:{d['kind']}",
                    "kind": "deadline_action",
                    "label": f"{d['label']} · {d['date']}",
                    "basis": d["basis"].get("derivation"),
                    "pass_id": pass_id,
                }
            )
    # 열린 사건의 요청 경로
    for c in store.list_cases(pass_id):
        if c.decision.value != "ACTION" or store.successor_case(c.case_id) is not None:
            continue
        for r in c.routes:
            rows.append(
                {
                    "key": f"route:{r.value}",
                    "kind": "route",
                    "label": f"{r.value} 경로로 요청서를 준비해요",
                    "basis": f"사건 {c.case_id}",
                    "pass_id": pass_id,
                }
            )
        break
    # 최근 답변 상태 (v15 답변 저장소를 읽는 #101 어댑터)
    for link in reply_mod.list_links(store):
        if link.get("pass_id") == pass_id and link.get("last_status") not in (None, "no_reply"):
            rows.append(
                {
                    "key": f"reply:{link['last_status']}",
                    "kind": "reply_action",
                    "label": f"상대 답변 상태: {link['last_status']}",
                    "basis": f"스레드 {link['thread_id']}",
                    "pass_id": pass_id,
                }
            )
    sup = suppressed(store, pass_id=pass_id)
    sup_keys = {s["recommendation_key"]: s for s in sup["items"]}
    for row in rows:
        hit = sup_keys.get(row["key"])
        row["suppressed"] = hit is not None
        row["shown"] = hit is None or not sup["enabled"]
        row["suppressed_reason"] = (
            None
            if not hit
            else f"이전에 {'·'.join(hit['actions'])}한 추천이에요 ({hit['count']}회)"
        )
    return rows


def summary(store, *, pass_id: str | None = None) -> dict[str, Any]:
    from app.personal import service as personal

    current = setting(store)
    memories = personal.list_memories(store)
    if pass_id:
        memories = [m for m in memories if m.scope.value == "global" or m.pass_id == pass_id]
    sup = suppressed(store, pass_id=pass_id)
    return {
        "setting": current,
        "feedback_count": len(list_feedback(store)),
        "suppressed": sup,
        "memories": {
            "total": len(memories),
            "confirmed": sum(1 for m in memories if m.confirmed_at is not None),
            "note": "기억은 /api/memories에서 수정·삭제할 수 있고,"
            " 지우면 바로 판단 경로에서 빠져요",
        },
        "facts_unchanged": True,
        "note": (
            "피드백은 추천 문구·순서에만 반영해요. 사건 판단·금액·경로는 사실 근거로만 계산해요. "
            "모델 재학습이나 자동 학습은 하지 않아요."
        ),
    }


__all__ = [
    "ACTIONS",
    "FEEDBACK",
    "FeedbackError",
    "KEY_PREFIXES",
    "SETTING",
    "TARGET_KINDS",
    "candidates",
    "list_feedback",
    "record",
    "set_enabled",
    "setting",
    "summary",
    "suppressed",
]
