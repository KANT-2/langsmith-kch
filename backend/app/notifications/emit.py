"""현재 데이터로 바로 발행하는 알림 (Wave 3 / 09 카탈로그 연결).

- N01 등록 완료 · N02 계약 정보 확인: 이용권 등록·문서 인식 확정 직후
- N03 등록 중단: 24시간 넘게 남은 문서 인식 초안 (스케줄러 tick)
- N25 요청서 준비: 다시 요청서를 준비했을 때 (draft 단위)
- N29 일부 환불 · N30 환불·이용 완료: H9 응답 직후
- N26 요청서 무효화·N23 공지 정정 등 파생 항목은 api/notifications.py가 사건에서 만든다
"""

from __future__ import annotations

from datetime import datetime

from app.approval.store import now
from app.notifications import catalog as cat
from app.notifications.store import NotificationRecord, put_notification
from app.schemas import Case, Draft, Pass, RefundCheck

FIELD_LABELS = {
    "contract.total_sessions": "이용 횟수",
    "contract.price": "결제 금액",
    "usage.used_sessions": "지금까지 사용한 횟수",
    "business.name": "업체 이름",
    "contract.product_name": "상품 이름",
    "contract.signed_on": "계약일",
    "payment.method": "결제 방법",
    "payment.amount": "결제 금액",
    "payment.paid_on": "결제일",
}


def won(amount: int | None) -> str:
    return "확인 필요" if amount is None else f"{amount:,}원"


def biz_name(p: Pass) -> str:
    return f"{p.business.name} {p.business.branch or ''}".strip()


def _emit(store, rec: NotificationRecord) -> NotificationRecord | None:
    return rec if put_notification(store, rec) else None


def missing_label(fields: list[str]) -> str:
    labels = [FIELD_LABELS.get(f, f) for f in fields]
    return "·".join(dict.fromkeys(labels))


def emit_pass_registered(
    store,
    p: Pass,
    *,
    missing: list[str] | None = None,
    warning: str | None = None,
    at: datetime | None = None,
) -> list[NotificationRecord]:
    """N01 등록 완료 + 필요하면 N02 계약 정보 확인."""
    at = at or now()
    out: list[NotificationRecord] = []
    total = p.contract.total_sessions
    rec = NotificationRecord(
        notification_id=f"ntf-N01-{p.pass_id}",
        code="N01",
        kind="info",
        title=cat.title_for("N01"),
        body=cat.body_for(
            "N01",
            biz=biz_name(p),
            product=p.contract.product_name,
            total=total if total is not None else "?",
        ),
        target={"type": "pass", "pass_id": p.pass_id},
        created_at=at,
        decision="ACTION",
        meta={"pass_id": p.pass_id},
    )
    if got := _emit(store, rec):
        out.append(got)

    detail = None
    fields = list(missing) if missing else list(p.missing_amount_inputs())
    if fields:
        detail = f"계약서에서 {missing_label(fields)} 정보를 확인하지 못했어요. 확인해 주세요."
    elif warning:
        detail = warning
    elif not p.contract.clauses:
        detail = "계약서에서 환불 조항을 확인하지 못했어요. 한 군데만 확인해 주세요."
    if detail:
        rec2 = NotificationRecord(
            notification_id=f"ntf-N02-{p.pass_id}",
            code="N02",
            kind="confirm",
            title=cat.title_for("N02"),
            body=cat.body_for("N02", detail=detail),
            target={"type": "pass", "pass_id": p.pass_id},
            created_at=at,
            decision="ACTION",
            meta={"pass_id": p.pass_id, "missing": fields},
        )
        if got := _emit(store, rec2):
            out.append(got)
    return out


def emit_intake_nudge(store, intake: dict, *, at: datetime) -> NotificationRecord | None:
    """N03 하다 만 등록 (24시간 지난 문서 인식 초안)."""
    intake_id = str(intake.get("intake_id", ""))
    rec = NotificationRecord(
        notification_id=f"ntf-N03-{intake_id}",
        code="N03",
        kind="info",
        title=cat.title_for("N03"),
        body=cat.body_for("N03"),
        target={"type": "intake", "intake_id": intake_id},
        created_at=at,
        decision="ACTION",
        meta={"intake_id": intake_id, "filename": intake.get("filename")},
    )
    return _emit(store, rec)


def emit_re_request_draft(
    store, case: Case, draft: Draft, *, today: str, at: datetime | None = None
) -> NotificationRecord | None:
    """N25 다시 준비한 요청서 초안."""
    at = at or now()
    rec = NotificationRecord(
        notification_id=f"ntf-N25-{draft.draft_id}",
        code="N25",
        kind="confirm",
        title=cat.title_for("N25"),
        body=f"지난 요청서의 날짜를 오늘({today})로 바꿔 다시 보낼 준비를 했어요.",
        target={
            "type": "draft",
            "draft_id": draft.draft_id,
            "case_id": case.case_id,
            "pass_id": case.pass_id,
        },
        created_at=at,
        decision="ACTION",
        meta={"draft_id": draft.draft_id, "requested_on": today},
    )
    return _emit(store, rec)


def emit_refund_partial(
    store, p: Pass, chk: RefundCheck, *, at: datetime, received: int | None
) -> NotificationRecord | None:
    """N29 일부 환불 — 받은 금액과 남은 금액을 알린다."""
    remaining = chk.remaining_amount
    rec = NotificationRecord(
        notification_id=f"ntf-N29-{chk.case_id}-{chk.expected_refund_on.isoformat()}",
        code="N29",
        kind="info",
        title=cat.title_for("N29"),
        body=cat.body_for("N29", received=won(received), remaining=won(remaining)),
        target={
            "type": "refund",
            "case_id": chk.case_id,
            "pass_id": chk.pass_id,
            "expected_refund_on": chk.expected_refund_on.isoformat(),
        },
        created_at=at,
        decision="ACTION",
        meta={
            "received_amount": received,
            "remaining_amount": remaining,
            "case_id": chk.case_id,
        },
    )
    return _emit(store, rec)


def emit_refund_completed(
    store, p: Pass, chk: RefundCheck, *, at: datetime, amount: int | None
) -> NotificationRecord | None:
    """N30 환불·이용 완료 — 제 돈이 제자리에."""
    rec = NotificationRecord(
        notification_id=f"ntf-N30-{chk.case_id}-{chk.expected_refund_on.isoformat()}",
        code="N30",
        kind="info",
        title=cat.title_for("N30"),
        body=cat.body_for("N30", biz=biz_name(p), amount=won(amount)),
        target={
            "type": "refund",
            "case_id": chk.case_id,
            "pass_id": chk.pass_id,
            "expected_refund_on": chk.expected_refund_on.isoformat(),
        },
        created_at=at,
        decision="ACTION",
        meta={"received_amount": amount, "case_id": chk.case_id},
    )
    return _emit(store, rec)
