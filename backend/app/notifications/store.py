"""발생한 알림 영속 저장소 (Wave 2 / 03).

- 저장 위치: 세션 저장소의 범용 문서 docs(kind=`notification`, doc_id=notification_id)
  → 세션(사용자)마다 따로 저장되고, Postgres면 재시작해도 남는다
- 같은 notification_id는 한 번만 저장한다 (멱등: tick을 다시 돌려도 중복 0건)
- 읽음 상태는 기존 알림함과 같은 `notif_read` 문서(doc_id=notification_id)를 쓴다
- `GET /api/notifications`는 이 저장소의 항목을 기존 사건 기반 항목과 합쳐 보여 준다
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AwareDatetime, Field

from app.schemas.common import Schema

NOTIFICATION = "notification"
READ = "notif_read"
KINDS = ("action", "confirm", "info")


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
