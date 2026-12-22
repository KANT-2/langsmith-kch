"""발생한 알림 영속 저장소 (Wave 2 / 03).

- 저장 위치: 세션 저장소의 범용 문서 docs(kind=`notification`, doc_id=notification_id)
  → 세션(사용자)마다 따로 저장되고, Postgres면 재시작해도 남는다
- 같은 notification_id는 한 번만 저장한다 (멱등: tick을 다시 돌려도 중복 0건)
- 읽음 상태는 기존 알림함과 같은 `notif_read` 문서(doc_id=notification_id)를 쓴다
- `GET /api/notifications`는 이 저장소의 항목을 기존 사건 기반 항목과 합쳐 보여 준다
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, Field

from app.schemas.common import Schema

NOTIFICATION = "notification"
READ = "notif_read"
# 유예/스누즈 영속 큐: doc_id = notification_id
DEFER = "notif_defer"
# 발송 기록: doc_id = "{notification_id}|{day}" (최소 간격·하루 한도 계산)
DELIVERY = "notif_delivery"
# 기존 알림 설정 문서 (Wave 3에서도 읽되 PersonalProfile/pass_pref가 우선)
SETTINGS = "notif_settings"
# Web Push 구독
PUSH_SUBSCRIPTION = "push_subscription"
PUSH_LOG = "push_log"
KINDS = ("action", "confirm", "info")
DEFER_REASONS = ("quiet_hours", "daily_limit", "user_snooze")


class NotificationRecord(Schema):
    """저장된 알림 한 건. `GET /api/notifications` 항목 모양과 같은 필드를 쓴다."""

    notification_id: str
    code: str  # N20 · N36 · N37 · HOLD · PASS_EXPIRY
    kind: Literal["action", "confirm", "info"]
    title: str
    body: str
    target: dict[str, Any]
    created_at: AwareDatetime
    source_event_id: str | None = None
    decision: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


def notification_id_for(target_type: str, ref: str) -> str:
    return f"ntf-{target_type}-{ref}"


def get_notification(store, notification_id: str) -> NotificationRecord | None:
    hit = store.get_doc(NOTIFICATION, notification_id)
    if hit is None:
        return None
    try:
        return NotificationRecord.model_validate(hit[1])
    except Exception:
        return None


def put_notification(store, record: NotificationRecord | dict) -> bool:
    """알림 저장. 같은 ID가 이미 있으면 덮어쓰지 않고 False (중복 0건)."""
    rec = (
        record
        if isinstance(record, NotificationRecord)
        else NotificationRecord.model_validate(record)
    )
    with store.lock:
        if store.get_doc(NOTIFICATION, rec.notification_id) is not None:
            return False
        store.put_doc(
            NOTIFICATION,
            rec.notification_id,
            rec.model_dump(mode="json"),
            expected_version=0,
        )
    return True


def list_notifications(store) -> list[NotificationRecord]:
    out: list[NotificationRecord] = []
    with store.lock:
        rows = store.list_docs(NOTIFICATION)
    for _doc_id, _version, body in rows:
        try:
            out.append(NotificationRecord.model_validate(body))
        except Exception:
            continue
    return sorted(out, key=lambda r: r.created_at, reverse=True)


def list_items(store) -> list[dict[str, Any]]:
    """GET /api/notifications 항목 모양(dict)으로 돌려준다. 읽음 상태 포함."""
    with store.lock:
        read_ids = {doc_id for doc_id, _, _ in store.list_docs(READ)}
        rows = store.list_docs(NOTIFICATION)
    items: list[dict[str, Any]] = []
    for _doc_id, _version, body in rows:
        try:
            rec = NotificationRecord.model_validate(body)
        except Exception:
            continue
        item = rec.model_dump(mode="json")
        item.pop("source_event_id", None)
        item.pop("decision", None)
        item.pop("meta", None)
        item["read"] = rec.notification_id in read_ids
        items.append(item)
    return sorted(items, key=lambda it: it["created_at"], reverse=True)


def existing_ids(store) -> set[str]:
    with store.lock:
        return {doc_id for doc_id, _, _ in store.list_docs(NOTIFICATION)}


def is_read(store, notification_id: str) -> bool:
    return store.get_doc(READ, notification_id) is not None


def mark_read(store, notification_id: str) -> bool:
    """읽음 처리 (여러 번 눌러도 1건). 알림이 저장돼 있지 않으면 False."""
    with store.lock:
        if store.get_doc(NOTIFICATION, notification_id) is None:
            return False
        if store.get_doc(READ, notification_id) is None:
            store.put_doc(READ, notification_id, {})
    return True


def unread_count(store) -> int:
    return sum(not it["read"] for it in list_items(store))


# ── 유예/스누즈 영속 큐 ─────────────────────────────────────────


def _aware_iso(value: datetime | str) -> str:
    if isinstance(value, str):
        return value
    return value.isoformat()


def get_deferral(store, notification_id: str) -> dict[str, Any] | None:
    hit = store.get_doc(DEFER, notification_id)
    return dict(hit[1]) if hit else None


def save_deferral(store, entry: dict[str, Any]) -> dict[str, Any]:
    """유예 큐에 넣는다. 같은 알림은 한 줄만 유지한다 (doc_id=notification_id)."""
    doc_id = str(entry["notification_id"])
    body = {**entry, "defer_until": _aware_iso(entry["defer_until"])}
    with store.lock:
        store.put_doc(DEFER, doc_id, body)
    return body


def delete_deferral(store, notification_id: str) -> bool:
    return store.delete_doc(DEFER, notification_id)


def list_deferrals(store) -> list[dict[str, Any]]:
    with store.lock:
        rows = store.list_docs(DEFER)
    out = [dict(body) for _doc_id, _version, body in rows]
    return sorted(out, key=lambda e: str(e.get("defer_until", "")))


def _parse_at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def active_deferrals(store, at: datetime) -> dict[str, dict[str, Any]]:
    """at 시점에 아직 유예 중인 항목 (notification_id → entry)."""
    out: dict[str, dict[str, Any]] = {}
    for entry in list_deferrals(store):
        until = _parse_at(entry.get("defer_until"))
        if until is not None and until > at:
            out[str(entry["notification_id"])] = entry
    return out


def due_deferrals(store, at: datetime) -> list[dict[str, Any]]:
    """at 시점에 유예가 끝나 다시 볼 항목."""
    out = []
    for entry in list_deferrals(store):
        until = _parse_at(entry.get("defer_until"))
        if until is None or until <= at:
            out.append(entry)
    return out


# ── 발송 기록 (최소 간격·하루 한도) ────────────────────────────


def _target_key(target: Any) -> str:
    return json.dumps(target or {}, sort_keys=True, ensure_ascii=False, default=str)


def record_delivery(
    store,
    *,
    notification_id: str,
    code: str,
    target: Any,
    classification: str,
    at: datetime,
) -> None:
    """보낸 알림 1건을 기록한다. 같은 알림·같은 날은 한 번만 남는다."""
    day = at.date().isoformat()
    body = {
        "notification_id": notification_id,
        "code": code,
        "target": target or {},
        "classification": classification,
        "at": at.isoformat(),
        "day": day,
    }
    with store.lock:
        store.put_doc(DELIVERY, f"{notification_id}|{day}", body, expected_version=None)


def delivery_records(store) -> list[dict[str, Any]]:
    with store.lock:
        rows = store.list_docs(DELIVERY)
    out = []
    for _doc_id, _version, body in rows:
        at = _parse_at(body.get("at"))
        if at is None:
            continue
        out.append({**body, "at_dt": at})
    return sorted(out, key=lambda r: r["at_dt"], reverse=True)


def was_delivered_on(store, notification_id: str, day: str) -> bool:
    return store.get_doc(DELIVERY, f"{notification_id}|{day}") is not None


def last_delivered(
    store,
    code: str,
    target: Any,
    *,
    before: datetime | None = None,
) -> datetime | None:
    wanted = _target_key(target)
    best: datetime | None = None
    for rec in delivery_records(store):
        if rec.get("code") != code or _target_key(rec.get("target")) != wanted:
            continue
        at: datetime = rec["at_dt"]
        if before is not None and at > before:
            continue
        if best is None or at > best:
            best = at
    return best


def delivered_general_on(store, day: str) -> int:
    return sum(
        1
        for rec in delivery_records(store)
        if rec.get("day") == day and rec.get("classification") == "general"
    )


# ── Web Push 구독 ────────────────────────────────────────────


def subscription_id_for(endpoint: str) -> str:
    return "sub-" + hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def get_push_subscription(store, subscription_id: str) -> dict[str, Any] | None:
    hit = store.get_doc(PUSH_SUBSCRIPTION, subscription_id)
    return dict(hit[1]) if hit else None


def list_push_subscriptions(store) -> list[dict[str, Any]]:
    with store.lock:
        rows = store.list_docs(PUSH_SUBSCRIPTION)
    return [dict(body) for _doc_id, _version, body in rows]


def save_push_subscription(store, body: dict[str, Any]) -> dict[str, Any]:
    doc_id = str(body["subscription_id"])
    with store.lock:
        store.put_doc(PUSH_SUBSCRIPTION, doc_id, body)
    return body


def delete_push_subscription(store, subscription_id: str) -> bool:
    return store.delete_doc(PUSH_SUBSCRIPTION, subscription_id)


def cleanup_expired_subscriptions(store, *, now_epoch_s: float | None = None) -> int:
    """expiration_time 이 지난 구독을 지운다 (만료된 기기로 계속 보내지 않게).

    브라우저 PushSubscription.expirationTime 은 epoch 밀리초(또는 null)다. 값이 아주 작으면
    초 단위로도 받아 준다 (1e11 미만). 지운 구독 수를 돌려준다.
    """
    import time

    now_s = time.time() if now_epoch_s is None else float(now_epoch_s)
    removed = 0
    for sub in list_push_subscriptions(store):
        exp = sub.get("expiration_time")
        if exp is None:
            continue
        try:
            exp_s = float(exp) / 1000.0 if float(exp) >= 1e11 else float(exp)
        except (TypeError, ValueError):
            continue
        if exp_s <= now_s and delete_push_subscription(store, str(sub["subscription_id"])):
            removed += 1
    return removed
