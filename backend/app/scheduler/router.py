"""EventKind → Case/Notification 라우터 (Wave 2 / 03).

발생한 이벤트(EventEnvelope)를 실제 알림 저장소(app/notifications/store.py)에 기록한다.
- 같은 이벤트는 몇 번을 돌아도 알림이 하나만 생긴다 (notification_id가 사건·이벤트에서 결정적)
- 판정이 아직 없는 이벤트(처리 중인 공지 등)는 None을 돌려주고, 다음 tick에서 다시 본다
- 알림 ID는 기존 알림함(`app/api/notifications.py`) 파생 항목과 같은 규칙(`ntf-{case_id}`)을 써서
  이중 표시를 막는다
"""

from __future__ import annotations

from typing import Any

from app.loans import service as loans
from app.notifications.store import NotificationRecord, notification_id_for
from app.schemas import Decision, DraftStatus, EventEnvelope, EventKind, NoticeType

CONFIRM_TITLE = "확인이 필요해요"


def _loan_notification(store, ev: EventEnvelope) -> NotificationRecord | None:
    rows = [
        r
        for r in loans.list_cases(store)
        if r["meta"].get("event_id") == ev.event_id and r["meta"].get("kind") == "deadline"
    ]
    if not rows:
        return None
    row = rows[0]
    case, meta = row["case"], row["meta"]
    if case["decision"] == "SILENT" or meta.get("invalidated"):
        return None
    loans_now = {x.loan_id: x for x in loans.list_loans(store)}
    loan = loans_now.get(case["loan_id"])
    if loan is None or meta.get("terms_version") != loan.terms_version:
        return None
    hold = case["decision"] == "HOLD"
    if hold:
        code, kind, title = "HOLD", "confirm", CONFIRM_TITLE
    else:
        if loan.status.value != "active":
            return None
        pref = loans.get_pref(store, loan.loan_id)
        if pref is None or pref.reminder_enabled is not True:
            return None
        arts = [loans.get_artifact(store, a) for a in case["artifact_ids"]]
        if any(a.status is DraftStatus.REJECTED for a in arts):
            return None
        code = "N37" if meta.get("offset") == 0 else "N36"
        kind = "action"
        title = "오늘은 돈 얘기해도 되는 날" if code == "N37" else "상환 예정일까지 3일 남았어요"
    return NotificationRecord(
        notification_id=f"ntf-{case['case_id']}",
        code=code,
        kind=kind,
        title=title,
        body=case["summary"],
        target={"type": "loan", "loan_id": loan.loan_id, "case_id": case["case_id"]},
        created_at=case["created_at"],
        source_event_id=ev.event_id,
        decision=case["decision"],
        meta={"offset": meta.get("offset")},
    )


def _notice_notification(store, ev: EventEnvelope) -> NotificationRecord | None:
    pass_id, notice_id = ev.ref.ref_id, ev.source_ref
    case = store.case_for_notice(pass_id, notice_id)
    if case is None:
        return None
    if case.decision is Decision.SILENT or store.successor_case(case.case_id) is not None:
        return None
    drafts = store.drafts_of(case)
    if drafts and all(d.status is DraftStatus.REJECTED for d in drafts):
        return None
    closure = (
        case.classification is not None and case.classification.notice_type is NoticeType.CLOSURE
    )
    if case.decision is Decision.ACTION and not closure:
        return None  # 이번 범위의 공지 알림은 운영 종료(N20)만
    hold = case.decision is Decision.HOLD
    return NotificationRecord(
        notification_id=f"ntf-{case.case_id}",
        code="HOLD" if hold else "N20",
        kind="confirm" if hold else "action",
        title=CONFIRM_TITLE if hold else "이용 중인 곳이 운영을 종료한대요",
        body=case.summary,
        target={"type": "case", "case_id": case.case_id, "pass_id": case.pass_id},
        created_at=case.created_at,
        source_event_id=ev.event_id,
        decision=case.decision.value,
    )


def _loan_case_notification(store, ev: EventEnvelope) -> NotificationRecord | None:
    rows = [
        r
        for r in loans.list_cases(store)
        if r["meta"].get("event_id") == ev.event_id and r["meta"].get("kind") != "deadline"
    ]
    if not rows:
        return None
    row = rows[0]
    case, meta = row["case"], row["meta"]
    if case["decision"] != "HOLD" or meta.get("invalidated"):
        return None
    return NotificationRecord(
        notification_id=f"ntf-{case['case_id']}",
        code="HOLD",
        kind="confirm",
        title=CONFIRM_TITLE,
        body=case["summary"],
        target={"type": "loan", "loan_id": case["loan_id"], "case_id": case["case_id"]},
        created_at=case["created_at"],
        source_event_id=ev.event_id,
        decision="HOLD",
    )


def _pass_expiry_notification(store, ev: EventEnvelope) -> NotificationRecord | None:
    p = store.get_pass(ev.ref.ref_id)
    if p is None or p.contract.expires_on is None:
        return None
    try:
        offset = int(ev.source_ref.rsplit("D-", 1)[1])
    except (IndexError, ValueError):
        offset = 0
    biz = f"{p.business.name} {p.business.branch or ''}".strip()
    if offset == 0:
        title = "오늘 이용권 유효기간이 끝나요"
    else:
        title = f"이용권 유효기간이 {offset}일 남았어요"
    body = (
        f"{biz} {p.contract.product_name} 유효기간은 {p.contract.expires_on.isoformat()}까지예요."
    )
    return NotificationRecord(
        notification_id=notification_id_for("expiry", ev.event_id),
        code="PASS_EXPIRY",
        kind="info",
        title=title,
        body=body,
        target={"type": "pass", "pass_id": p.pass_id},
        created_at=ev.received_at,
        source_event_id=ev.event_id,
        decision="ACTION",
        meta={"expires_on": p.contract.expires_on.isoformat(), "offset": offset},
    )


def notification_for_event(store, event: EventEnvelope) -> NotificationRecord | None:
    """이벤트 하나가 알림이 되는지 정한다. 알림이 아니면 None."""
    if event.kind is EventKind.DEADLINE:
        return _loan_notification(store, event)
    if event.kind is EventKind.NOTICE:
        return _notice_notification(store, event)
    if event.kind is EventKind.PASS_EXPIRY:
        return _pass_expiry_notification(store, event)
    if event.kind in (EventKind.LOAN_RESPONSE, EventKind.REPAYMENT, EventKind.LOAN_MESSAGE):
        return _loan_case_notification(store, event)
    return None


def route_event(store, event: EventEnvelope) -> bool:
    """이벤트 하나를 알림 저장소에 기록. 새로 저장됐으면 True (중복이면 False)."""
    from app.notifications import store as notification_store

    rec: NotificationRecord | None = notification_for_event(store, event)
    if rec is None:
        return False
    return notification_store.put_notification(store, rec)


def route_pending(store) -> dict[str, Any]:
    """이벤트 장부(docs kind `events`) 전체를 훑어 아직 없는 알림을 만든다 (멱등)."""
    created = 0
    scanned = 0
    with store.lock:
        rows = store.list_docs("events")
    for _doc_id, _version, body in rows:
        try:
            ev = EventEnvelope.model_validate(body)
        except Exception:
            continue
        scanned += 1
        if route_event(store, ev):
            created += 1
    return {"events_scanned": scanned, "notifications_new": created}
