"""알림함 G3 (최소). 사건·차용 판단 기록에서 만들어 보여 준다. 알림을 따로 저장하지 않는다.

나경 12/18 범위: N20(운영 종료 공지) · N36(상환 D-3) · N37(상환 당일) + 확인 요청(HOLD)
- H9 환불 예정일 경과 확인(N28)은 환불 예정일 문서(app/passes/refund_check.py)에서 만든다.
- Personal과 알림 정책을 통과한 결과만: SILENT는 알림·배지·배너 0, HOLD는 확인 요청만
- 거절한 결과물, 알림 끔, 상환 완료, 정정·조건 변경으로 바뀐 이전 결과는 빼거나 최신 것으로 갱신
- 읽음 상태와 발송 기록만 저장한다(docs). 웹 푸시는 이번 범위에서 제외 (인앱 + 모의 배너)
- 발송 정책(조용한 시간 21–09 · 일반 알림 하루 1번, 위험 알림 예외)은 app/notifications/policy.py,
  적용은 POST /api/notifications/dispatch. GET /api/notifications는 결과 목록 그대로다
"""

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.approval.store import now
from app.loans import service as loans
from app.notifications import policy
from app.notifications import store as notification_store
from app.passes.refund_check import list_checks
from app.schemas import (
    Decision,
    DraftStatus,
    NoticeType,
    QuietHours,
    ReasonCode,
    RefundCheckStatus,
)

from .deps import Store

router = APIRouter(prefix="/api", tags=["notifications"])

READ = "notif_read"
SETTINGS = "notif_settings"
SENT = "notif_sent"
CONFIRM_TITLE = "확인이 필요해요"
STATUS_CLOSED_TITLE = "다니던 곳이 폐업한 것으로 조회돼요"


def _notice_items(store) -> list[dict]:
    out = []
    for c in store.list_cases():
        if c.decision is Decision.SILENT or store.successor_case(c.case_id) is not None:
            continue  # 조용히 / 정정으로 새 사건이 생기면 이전 것은 빼고 최신만
        p = store.get_pass(c.pass_id)
        if p is None or p.is_settled():
            continue
        drafts = store.drafts_of(c)
        if drafts and all(d.status is DraftStatus.REJECTED for d in drafts):
            continue  # 사용자가 모두 거절
        closure = (
            c.classification is not None and c.classification.notice_type is NoticeType.CLOSURE
        )
        status_closed = ReasonCode.STATUS_CLOSED_NO_NOTICE in c.reasons
        if c.decision is Decision.ACTION and not (closure or status_closed):
            continue  # 이번 범위의 공지 알림은 운영 종료(N20) · 잠수 폐업(N20)만
        hold = c.decision is Decision.HOLD
        if hold:
            title = CONFIRM_TITLE
        elif status_closed:
            title = STATUS_CLOSED_TITLE
        else:
            title = "이용 중인 곳이 운영을 종료한대요"
        out.append(
            {
                "notification_id": f"ntf-{c.case_id}",
                "code": "HOLD" if hold else "N20",
                "kind": "confirm" if hold else "action",
                "title": title,
                "body": c.summary,
                "target": {"type": "case", "case_id": c.case_id, "pass_id": c.pass_id},
                "created_at": c.created_at.isoformat(),
            }
        )
    return out


def _loan_items(store) -> list[dict]:
    out = []
    current = {x.loan_id: x for x in loans.list_loans(store)}
    for row in loans.list_cases(store):
        case, meta = row["case"], row["meta"]
        loan = current.get(case["loan_id"])
        if case["decision"] == "SILENT" or meta["invalidated"] or loan is None:
            continue
        if meta["terms_version"] != loan.terms_version:
            continue  # 상환일 등 조건이 바뀌면 옛 알림은 빼고 새 기준으로
        if meta["kind"] == "terms":
            continue  # 사용자가 직접 입력한 결과는 알리지 않음 (화면에서 바로 보임)
        hold = case["decision"] == "HOLD"
        if meta["kind"] == "deadline" and not hold:
            if loan.status.value != "active":
                continue  # 상환 완료·취소
            if loans.get_pref(store, loan.loan_id) is None or not _reminder_on(store, loan.loan_id):
                continue  # 알림을 끔 (만든 뒤에 끈 경우 포함)
            arts = [loans.get_artifact(store, a) for a in case["artifact_ids"]]
            if any(a.status is DraftStatus.REJECTED for a in arts):
                continue  # 이번 기한은 보내지 않기로 함
            code = "N37" if meta.get("offset") == 0 else "N36"
            title = (
                "오늘은 돈 얘기해도 되는 날" if code == "N37" else "상환 예정일까지 3일 남았어요"
            )
        elif hold:
            code, title = "HOLD", CONFIRM_TITLE
        else:
            continue  # 차용의 다른 ACTION(상환 반영 등)은 이번 범위 밖
        out.append(
            {
                "notification_id": f"ntf-{case['case_id']}",
                "code": code,
                "kind": "confirm" if hold else "action",
                "title": title,
                "body": case["summary"],
                "target": {"type": "loan", "loan_id": loan.loan_id, "case_id": case["case_id"]},
                "created_at": case["created_at"],
            }
        )
    return out


def _reminder_on(store, loan_id: str) -> bool:
    return loans.get_pref(store, loan_id).reminder_enabled is True


def _refund_items(store) -> list[dict]:
    """H9 환불 예정일 경과 확인 요청 (N28). 예정일이 지나 확인을 여쭤본 뒤, 응답 전인 건만."""
    out = []
    for chk in list_checks(store):
        if chk.status is not RefundCheckStatus.WAITING or chk.checked_event_id is None:
            continue  # 응답했거나 아직 예정일이 지나지 않음
        if store.successor_case(chk.case_id) is not None:
            continue
        p = store.get_pass(chk.pass_id)
        if p is None or p.is_settled():
            continue  # 해결된 이용권은 조용히
        name = f"{p.business.name} {p.business.branch or ''}".strip()
        out.append(
            {
                "notification_id": f"ntf-refund-{chk.checked_event_id}",
                "code": "N28",
                "kind": "confirm",
                "title": "환불 예정일이 지났어요",
                "body": f"{name} 환불을 받으셨는지 확인해 주세요.",
                "target": {
                    "type": "refund",
                    "case_id": chk.case_id,
                    "pass_id": chk.pass_id,
                    "expected_refund_on": chk.expected_refund_on.isoformat(),
                },
                "created_at": (chk.checked_at or chk.updated_at).isoformat(),
            }
        )
    return out


def _all(store) -> list[dict]:
    derived = _notice_items(store) + _loan_items(store) + _refund_items(store)
    derived_ids = {it["notification_id"] for it in derived}
    # Wave 2: 스케줄러·이벤트 라우터가 저장한 알림을 합친다.
    # - 같은 ID(ntf-{case_id})는 파생 항목을 우선한다 (거절·정정·알림 끔을 파생이 판단)
    # - 사건·차용에 붙은 저장본은 파생이 보여 줄 때만 보인다 (파생이 빠지면 숨김 유지)
    stored = [
        it
        for it in notification_store.list_items(store)
        if it["notification_id"] not in derived_ids
        and (it.get("target") or {}).get("type") not in ("case", "loan")
    ]
    items = derived + stored
    read = {doc_id for doc_id, _, _ in store.list_docs(READ)}
    for it in items:
        it["read"] = it["notification_id"] in read
    return sorted(items, key=lambda it: it["created_at"], reverse=True)


@router.get("/notifications")
def list_notifications(store: Store):
    """{items, unread}. unread = 배지 숫자. 비면 items=[] (빈 상태)."""
    items = _all(store)
    return {"items": items, "unread": sum(not it["read"] for it in items)}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, store: Store):
    if not any(it["notification_id"] == notification_id for it in _all(store)):
        raise HTTPException(404, f"알림 없음: {notification_id}")
    with store.lock:
        if store.get_doc(READ, notification_id) is None:
            store.put_doc(READ, notification_id, {})
    return {"notification_id": notification_id, "read": True}


# ── 알림 발송 정책: 조용한 시간(기본 21–09) · 일반 알림 하루 1번 (위험 알림 예외) ──


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quiet_hours: QuietHours = Field(default_factory=QuietHours)
    daily_notification_limit: int = Field(default=policy.DEFAULT_DAILY_LIMIT, ge=0, le=10)


class DispatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: AwareDatetime | None = None  # 판단 시각. 비우면 지금(KST)
    commit: bool = True  # True면 보낸 알림을 오늘 기록 (하루 한도 계산에 쓴다)


def _settings(store) -> tuple[QuietHours, int]:
    hit = store.get_doc(SETTINGS, "me")
    body = hit[1] if hit else {}
    try:
        quiet = QuietHours.model_validate(body.get("quiet_hours", {}))
    except Exception:  # 깨진 설정은 기본값(21–09)으로
        quiet = QuietHours()
    limit = body.get("daily_notification_limit", policy.DEFAULT_DAILY_LIMIT)
    if not isinstance(limit, int) or not 0 <= limit <= 10:
        limit = policy.DEFAULT_DAILY_LIMIT
    return quiet, limit


@router.get("/notifications/settings")
def get_notification_settings(store: Store):
    quiet, limit = _settings(store)
    return {
        "quiet_hours": quiet.model_dump(mode="json"),
        "daily_notification_limit": limit,
    }


@router.put("/notifications/settings")
def put_notification_settings(body: SettingsIn, store: Store):
    with store.lock:
        store.put_doc(
            SETTINGS,
            "me",
            {
                "quiet_hours": body.quiet_hours.model_dump(mode="json"),
                "daily_notification_limit": body.daily_notification_limit,
            },
        )
    return {
        "quiet_hours": body.quiet_hours.model_dump(mode="json"),
        "daily_notification_limit": body.daily_notification_limit,
    }


@router.post("/notifications/dispatch")
def dispatch_notifications(store: Store, body: DispatchIn | None = None):
    """지금 알림 목록을 조용한 시간·일일 한도에 맞춰 보낼지 정한다.

    - 위험 알림(운영 종료·잠수 폐업, N20)은 조용한 시간과 일일 한도를 건너뛰고 바로 보낸다
    - 일반 알림은 조용한 시간이면 아침 9시로, 오늘 한도를 채웠으면 다음 날로 미룬다
    - commit=True면 오늘 보낸 일반 알림을 기록한다 (다시 부르면 그만큼 한도에서 뺀다)
    """
    at = body.at if body is not None and body.at is not None else now()
    commit = body.commit if body is not None else True
    day = at.astimezone(policy.KST).date().isoformat()
    with store.lock:
        quiet, limit = _settings(store)
        hit = store.get_doc(SENT, day)
        sent = hit[1] if hit else {}
        sent_general = list(dict.fromkeys(sent.get("general", [])))
        already_sent = set()
        for _, _, record in store.list_docs(SENT):
            already_sent.update(record.get("general", []))
            already_sent.update(record.get("urgent", []))
        items = [it for it in _all(store) if it["notification_id"] not in already_sent]
        plans = policy.plan_delivery(
            items,
            at,
            quiet=quiet,
            sent_general_today=len(sent_general),
            daily_limit=limit,
        )
        if commit:
            newly = [
                p.notification_id
                for p in plans
                if p.deliver and p.classification is policy.NotificationClass.GENERAL
            ]
            urgent = [
                p.notification_id
                for p in plans
                if p.deliver and p.classification is not policy.NotificationClass.GENERAL
            ]
            if newly or urgent:
                sent_general.extend(newly)
                store.put_doc(
                    SENT,
                    day,
                    {"general": sent_general, "urgent": [*sent.get("urgent", []), *urgent]},
                )
    by_id = {it["notification_id"]: it for it in items}
    delivered = [
        {
            "notification_id": p.notification_id,
            "classification": p.classification.value,
            "reason": p.reason,
            "code": by_id[p.notification_id]["code"],
            "title": by_id[p.notification_id]["title"],
        }
        for p in plans
        if p.deliver
    ]
    held = [
        {
            "notification_id": p.notification_id,
            "classification": p.classification.value,
            "reason": p.reason,
            "defer_until": p.defer_until.isoformat() if p.defer_until else None,
            "code": by_id[p.notification_id]["code"],
            "title": by_id[p.notification_id]["title"],
        }
        for p in plans
        if not p.deliver
    ]
    return {
        "at": at.isoformat(),
        "quiet_hours": quiet.model_dump(mode="json"),
        "daily_notification_limit": limit,
        "sent_general_today": len(sent_general),
        "delivered": delivered,
        "held": held,
    }
