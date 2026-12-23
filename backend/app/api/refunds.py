"""H9 환불 예정일 경과 확인 · A12/A13 후속 조치 · 다시 요청서 준비 (Wave 3 / 10 S17).

- PUT  /api/cases/{case_id}/refund-plan  {"expected_refund_on", "route"?}
    환불 사건의 예정일을 기록한다 (GET으로 조회). RECEIVED만 409로 막고,
    NOT_RECEIVED·PARTIAL·LATER 뒤에는 새 예정일을 다시 등록할 수 있다 (이력 보존)
- POST /api/passes/refund-checks  {"as_of"?, "replay_id"?}
    예정일이 지났는데 입금 확인이 없으면 H9 확인 요청 이벤트(N28)를 만든다
    정정·대체된 사건은 자동 제외하고 대기 중 확인을 새 사건으로 옮기거나 접는다
- GET  /api/passes/refund-checks  → {"seen": [...], "checks": [...]}
- POST /api/cases/{case_id}/refund-check  {"response", "received_amount"?, "at"?}
    4가지 응답: received / partial / not_received / later
    received     → REFUND_RECEIVED(settles_all=True) · N30 · 같은 사건 N20 정리 · 이후 SILENT
    partial      → received_amount/remaining_amount · settles_all=False · N29
    not_received → A12/A13 next_steps 영속 저장 · 새 예정일 재등록 가능
    later        → 3일 유예(snooze_until) 뒤 다시 질문
- POST /api/cases/{case_id}/re-request
    이미 보낸 요청서의 날짜만 오늘 기준으로 바꿔 새 초안 생성 (N25)
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.approval import snapshot as snapshot_mod
from app.approval.store import KST, new_id, now
from app.events.refund_check import (
    LATER_SNOOZE_DAYS,
    awaits_due_date,
    expected_refund_amount,
    follow_up_detail,
    follow_up_steps,
    is_overdue,
)
from app.notifications import emit as notify_emit
from app.passes.refund_check import (
    REFUND_SEEN,
    derive_check,
    get_check,
    list_checks,
    run_refund_checks,
    save_check,
)
from app.schemas import (
    Draft,
    DraftOrigin,
    DraftStatus,
    RecordKind,
    RefundCheck,
    RefundCheckReply,
    RefundCheckStatus,
    RefundResponseRecord,
    Resolution,
    ResolutionKind,
    Route,
)

from .deps import Store

router = APIRouter(prefix="/api", tags=["refunds"])


class RefundPlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_refund_on: date  # 약속한 환불 예정일
    route: Route | None = None  # 비우면 사건 경로 중 환불 경로(센터 우선)


class RefundTickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: AwareDatetime | None = None  # 판단 기준 시각. 비우면 지금(KST)
    replay_id: str | None = Field(default=None, max_length=40)


class RefundCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response: RefundCheckReply
    received_amount: int | None = Field(default=None, ge=0)  # partial일 때 필수
    at: AwareDatetime | None = None  # 응답 시각. 비우면 지금(KST)
    # 화면이 누를 때마다 새로 만드는 요청 id. 같은 id는 같은 응답(두 번 누름·재전송),
    # 다른 id는 같은 금액이라도 새 입금으로 센다 (QA-P1-01).
    # id가 없으면 예전처럼 같은 금액을 한 번으로 본다
    client_request_id: str | None = Field(default=None, min_length=8, max_length=80)

    @model_validator(mode="after")
    def _partial_needs_amount(self) -> RefundCheckIn:
        if self.response is RefundCheckReply.PARTIAL:
            if self.received_amount is None or self.received_amount <= 0:
                raise ValueError("partial 응답에는 받은 금액(received_amount)이 필요해요")
        return self


def _conflict(code: str, detail: str, status: int = 409, **extra: object) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


def _unprocessable(code: str, detail: str, **extra: object) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=422)


def _case_or_404(store, case_id: str):
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(404, f"사건 없음: {case_id}")
    return case


def _fmt_won(value: int | None) -> str:
    return "확인 필요" if value is None else f"{value:,}원"


def _route_for(case, route: Route | None) -> Route | None:
    if route is not None:
        return route if route in case.routes else None
    if Route.BUSINESS in case.routes:
        return Route.BUSINESS
    return case.routes[0] if case.routes else None


def _previous_record(chk: RefundCheck) -> RefundResponseRecord | None:
    """이미 응답한 기록이 있고 아직 history에 없으면 옮겨 둘 기록."""
    if chk.responded_at is None:
        return None
    try:
        reply = RefundCheckReply(chk.status.value)
    except ValueError:
        return None
    if any(
        h.response is reply
        and h.at == chk.responded_at
        and h.expected_refund_on == chk.expected_refund_on
        for h in chk.history
    ):
        return None
    return RefundResponseRecord(
        response=reply,
        at=chk.responded_at,
        expected_refund_on=chk.expected_refund_on,
        received_amount=chk.received_amount,
        remaining_amount=chk.remaining_amount,
        received_total=chk.received_amount,
        snooze_until=chk.snooze_until,
    )


def _last_partial_amount(chk: RefundCheck) -> int | None:
    """마지막 '일부만 받았어요' 응답에서 그때 받은 금액 (같은 응답 두 번 누름 판별용)."""
    last = next((h for h in reversed(chk.history) if h.response is RefundCheckReply.PARTIAL), None)
    return last.received_amount if last is not None else chk.received_amount


@router.put("/cases/{case_id}/refund-plan", response_model=RefundCheck)
def put_refund_plan(case_id: str, body: RefundPlanIn, store: Store):
    """환불 예정일 기록. 해결(RECEIVED)된 사건만 409, 응답 뒤 새 예정일은 재등록 허용."""
    case = _case_or_404(store, case_id)
    if not case.routes:
        return _conflict(
            "not_refund_case", "환불을 진행 중인 사건이 아니에요 (요청서 경로가 없는 사건)"
        )
    route = _route_for(case, body.route)
    if route is None:
        return _unprocessable(
            "invalid_route",
            "이 사건의 요청 경로가 아니에요",
            routes=[r.value for r in case.routes],
        )
    with store.lock:
        if store.successor_case(case_id) is not None:
            return _conflict("superseded", "정정·대체된 사건이에요. 새 사건에서 기록해 주세요")
        p = store.get_pass(case.pass_id)
        if p is None:
            raise HTTPException(404, f"이용권 없음: {case.pass_id}")
        if p.is_settled():
            return _conflict("already_resolved", "이미 해결된 이용권이에요")
        cur = get_check(store, case_id)
        at = now()
        if cur is not None and cur.status is RefundCheckStatus.RECEIVED:
            return _conflict("already_resolved", "이미 환불을 다 받은 사건이에요")
        history = list(cur.history) if cur else []
        if cur is not None:
            prev = _previous_record(cur)
            if prev is not None:
                history.append(prev)
        same_waiting_plan = (
            cur is not None
            and cur.status is RefundCheckStatus.WAITING
            and cur.expected_refund_on == body.expected_refund_on
        )
        if cur is not None and cur.expected_refund_amount is not None:
            # 최초 예상 환불액은 새 예정일을 다시 잡아도 그대로 둔다. 누적 수령액·남은 금액도 유지
            # (12/21 P0 r2: 예전에는 남은 금액으로 덮어써서 누적이 초기화됐다)
            expected = cur.expected_refund_amount
        else:
            expected = expected_refund_amount(p)
        checked_event_id = cur.checked_event_id if (cur and same_waiting_plan) else None
        checked_on = cur.checked_on if (cur and same_waiting_plan) else None
        checked_at = cur.checked_at if (cur and same_waiting_plan) else None
        snooze_until = cur.snooze_until if (cur and same_waiting_plan) else None
        reask_count = cur.reask_count if (cur and same_waiting_plan) else 0
        check = RefundCheck(
            case_id=case_id,
            pass_id=case.pass_id,
            expected_refund_on=body.expected_refund_on,
            route=route,
            status=RefundCheckStatus.WAITING,
            created_at=cur.created_at if cur else at,
            updated_at=at,
            checked_event_id=checked_event_id,
            checked_on=checked_on,
            checked_at=checked_at,
            responded_at=cur.responded_at if cur else None,
            next_steps=[],
            next_steps_detail=[],
            installment_dispute=None,
            expected_refund_amount=expected,
            received_amount=cur.received_amount if cur else None,
            remaining_amount=cur.remaining_amount if cur else None,
            snooze_until=snooze_until,
            reask_count=reask_count,
            history=history,
        )
        check = derive_check(check)
        save_check(store, check)
        if not same_waiting_plan:  # 같은 예정일을 다시 보내면 기록을 또 남기지 않는다
            left = check.remaining_amount if check.remaining_amount is not None else expected
            store.record(
                RecordKind.DECIDED,
                f"H9 환불 예정일 기록: {body.expected_refund_on.isoformat()}"
                f" (남은 금액 {_fmt_won(left)})",
                case_id,
            )
    return check


@router.get("/cases/{case_id}/refund-plan", response_model=RefundCheck)
def get_refund_plan(case_id: str, store: Store):
    _case_or_404(store, case_id)
    check = get_check(store, case_id)
    if check is None:
        raise HTTPException(404, "환불 예정일이 기록되지 않았어요")
    return check


@router.post("/passes/refund-checks")
def tick_refund_checks(store: Store, body: RefundTickIn | None = None):
    """예정일이 지난 환불 건에 H9 확인 요청 이벤트를 만든다 (정정·대체 사건 자동 제외)."""
    as_of = (body.as_of if body is not None else None) or now()
    replay_id = body.replay_id if body is not None else None
    with store.lock:
        events = run_refund_checks(store, as_of=as_of, replay_id=replay_id, now_fn=now)
    return {
        "as_of": as_of.isoformat(),
        "count": len(events),
        "events": [e.event.model_dump(mode="json") for e in events],
        "checks": [
            {"case_id": e.check.case_id, "round": e.round_no, "event_id": e.event.event_id}
            for e in events
        ],
    }


@router.get("/passes/refund-checks")
def list_refund_checks(store: Store):
    """지금까지 점검한 환불 예정일 키와 환불 확인 문서 목록."""
    return {
        "seen": [doc_id for doc_id, _, _ in store.list_docs(REFUND_SEEN)],
        "checks": [c.model_dump(mode="json") for c in list_checks(store)],
    }


def _result(
    chk: RefundCheck,
    *,
    status: str,
    codes: list[str],
) -> dict:
    return {
        "case_id": chk.case_id,
        "pass_id": chk.pass_id,
        "expected_refund_on": chk.expected_refund_on.isoformat(),
        "route": chk.route.value,
        "response": chk.status.value,
        "status": status,
        "settles_all": chk.status is RefundCheckStatus.RECEIVED,
        "silent_after": chk.status is RefundCheckStatus.RECEIVED,
        "next_steps": chk.next_steps,
        "next_steps_detail": [x.model_dump(mode="json") for x in chk.next_steps_detail],
        "installment_dispute": (
            chk.installment_dispute.model_dump(mode="json")
            if chk.installment_dispute is not None
            else None
        ),
        "expected_refund_amount": chk.expected_refund_amount,
        "received_amount": chk.received_amount,
        "remaining_amount": chk.remaining_amount,
        "progress_pct": chk.progress_pct,
        "next_check_on": chk.next_check_on.isoformat() if chk.next_check_on else None,
        "snooze_until": chk.snooze_until.isoformat() if chk.snooze_until else None,
        "responded_at": chk.responded_at.isoformat() if chk.responded_at else None,
        "notifications": codes,
        "catalog_codes": codes,
    }


STATUS_LABEL = {
    RefundCheckReply.RECEIVED: "resolved",
    RefundCheckReply.PARTIAL: "partial",
    RefundCheckReply.NOT_RECEIVED: "follow_up",
    RefundCheckReply.LATER: "snoozed",
}


@router.post("/cases/{case_id}/refund-check")
def respond_refund_check(case_id: str, body: RefundCheckIn, store: Store):
    """H9 응답 — 네, 다 받았어요 / 일부만 받았어요 / 아직 못 받았어요 / 나중에."""
    _case_or_404(store, case_id)
    with store.lock:
        # 정정·대체된 사건은 옛 화면·옛 탭에서 보낸 응답도 받지 않는다 (PUT refund-plan과 같은 409)
        if store.successor_case(case_id) is not None:
            return _conflict("superseded", "정정·대체된 사건이에요. 새 사건에서 기록해 주세요")
        chk = get_check(store, case_id)
        if chk is None:
            return _conflict("no_refund_plan", "환불 예정일이 기록되지 않은 사건이에요")
        if chk.status is RefundCheckStatus.SUPERSEDED:
            return _conflict("superseded", "정정·대체된 사건이에요. 새 사건에서 기록해 주세요")
        want = body.response
        at = body.at or now()
        # 들어온 돈(다 받음·일부)은 예정일 전에도 기록한다. '못 받음·나중에'는 약속한 날이
        # 지나야 답할 수 있다. 자동 점검이 돌지 않았어도 날짜가 지났으면 받는다
        if (
            want in (RefundCheckReply.NOT_RECEIVED, RefundCheckReply.LATER)
            and awaits_due_date(chk)
            and not is_overdue(chk.expected_refund_on, at)
        ):
            return _conflict(
                "not_due", "아직 약속한 날이 지나지 않았어요. 그날이 지나면 여쭤볼게요"
            )
        p = store.get_pass(chk.pass_id)
        rid = body.client_request_id
        seen = rid is not None and any(h.request_id == rid for h in chk.history)
        # 같은 응답을 두 번 눌러도 같은 결과 (responded_at을 덮어쓰지 않는다)
        if seen or (
            chk.status.value == want.value
            and (
                want is not RefundCheckReply.PARTIAL
                or (rid is None and body.received_amount == _last_partial_amount(chk))
            )
        ):
            codes = (
                ["N30"]
                if chk.status is RefundCheckStatus.RECEIVED
                else (["N29"] if chk.status is RefundCheckStatus.PARTIAL else [])
            )
            return _result(chk, status=STATUS_LABEL[want], codes=codes)
        if chk.status is RefundCheckStatus.RECEIVED:
            return _conflict("already_resolved", "이미 환불을 받았다고 확인한 사건이에요")

        expected = chk.expected_refund_amount
        if expected is None and p is not None:
            expected = expected_refund_amount(p)

        if want is RefundCheckReply.RECEIVED:
            if p is None:
                raise HTTPException(404, f"이용권 없음: {chk.pass_id}")
            prior = chk.received_amount or 0
            left = expected - prior if expected is not None else None
            if expected is None and body.received_amount is None:
                # 예상액도 입력 금액도 모르면 '전액 받음'을 확인할 근거가 없다 (1222 독립 QA)
                return _unprocessable(
                    "amount_required",
                    "환불 예상액을 알 수 없어요. 받은 금액을 입력해 주세요",
                    expected_refund_amount=None,
                    received_amount=chk.received_amount,
                    remaining_amount=None,
                )
            if body.received_amount is not None:
                rest: int | None = body.received_amount
                # 남은 금액과 1원이라도 다르면 해결로 기록하지 않는다 (12/21 P0 r5).
                # 상태·금액·알림·처리 기록은 그대로 둔다
                bad = left is not None and body.received_amount != left
                if body.received_amount <= 0 or bad:
                    return _unprocessable(
                        "invalid_amount",
                        "남은 금액과 다르면 '일부만 받았어요'로 기록해 주세요",
                        expected_refund_amount=expected,
                        received_amount=chk.received_amount,
                        remaining_amount=left,
                    )
            else:
                rest = left
            total_received: int | None = prior + rest if rest is not None else (prior or None)
            if not any(
                r.kind is ResolutionKind.REFUND_RECEIVED and r.settles_all for r in p.resolutions
            ):
                p.resolutions.append(
                    Resolution(
                        kind=ResolutionKind.REFUND_RECEIVED,
                        route=chk.route,
                        settles_all=True,
                        recorded_at=at,
                        note="환불 받았어요 (H9 확인)",
                    )
                )
                store.save_pass(p)
            history = list(chk.history)
            history.append(
                RefundResponseRecord(
                    response=want,
                    at=at,
                    expected_refund_on=chk.expected_refund_on,
                    received_amount=rest,
                    remaining_amount=0,
                    received_total=total_received,
                    request_id=rid,
                )
            )
            chk = chk.model_copy(
                update={
                    "status": RefundCheckStatus.RECEIVED,
                    "responded_at": at,
                    "updated_at": at,
                    "next_steps": [],
                    "next_steps_detail": [],
                    "installment_dispute": None,
                    "received_amount": total_received,
                    "remaining_amount": 0,
                    "snooze_until": None,
                    "history": history,
                }
            )
            chk = derive_check(chk)
            save_check(store, chk)
            store.record(
                RecordKind.DECIDED,
                "H9 환불 확인: 받았어요 → 해결 완료 "
                f"(이후 소식은 조용히 넘김, {_fmt_won(total_received)})",
                case_id,
            )
            codes: list[str] = []
            if notify_emit.emit_refund_completed(store, p, chk, at=at, amount=total_received):
                codes.append("N30")
            return _result(chk, status="resolved", codes=codes)

        if want is RefundCheckReply.PARTIAL:
            amount = int(body.received_amount or 0)  # 이번에 받은 금액
            prior = chk.received_amount or 0  # 지금까지 받은 누적
            left = expected - prior if expected is not None else None
            if left is not None and amount >= left:
                # 남은 금액 이상이면 일부가 아니다. 상태·금액·알림·기록은 바꾸지 않는다
                return _unprocessable(
                    "invalid_amount",
                    "남은 금액을 다 받았으면 '다 받았어요'로 기록해 주세요"
                    if amount == left
                    else "받은 금액이 남은 금액보다 클 수 없어요",
                    expected_refund_amount=expected,
                    received_amount=chk.received_amount,
                    remaining_amount=left,
                )
            total = prior + amount
            remaining = expected - total if expected is not None else None
            if p is None:
                raise HTTPException(404, f"이용권 없음: {chk.pass_id}")
            p.resolutions.append(
                Resolution(
                    kind=ResolutionKind.REFUND_RECEIVED,
                    route=chk.route,
                    settles_all=False,
                    recorded_at=at,
                    note=f"일부 환불 받았어요 (H9 확인, {_fmt_won(amount)})",
                )
            )
            store.save_pass(p)
            steps = follow_up_steps(p)
            detail, dispute = follow_up_detail(p)
            history = list(chk.history)
            history.append(
                RefundResponseRecord(
                    response=want,
                    at=at,
                    expected_refund_on=chk.expected_refund_on,
                    received_amount=amount,
                    remaining_amount=remaining,
                    received_total=total,
                    request_id=rid,
                )
            )
            chk = chk.model_copy(
                update={
                    "status": RefundCheckStatus.PARTIAL,
                    "responded_at": at,
                    "updated_at": at,
                    "next_steps": steps,
                    "next_steps_detail": detail,
                    "installment_dispute": dispute,
                    "expected_refund_amount": expected,
                    "received_amount": total,
                    "remaining_amount": remaining,
                    "snooze_until": None,
                    "history": history,
                }
            )
            chk = derive_check(chk)
            save_check(store, chk)
            store.record(
                RecordKind.DECIDED,
                "H9 환불 확인: 일부만 받았어요 → "
                f"{_fmt_won(amount)} 받음 (누적 {_fmt_won(total)}), "
                f"남은 금액 {_fmt_won(remaining)} 계속 챙김",
                case_id,
            )
            codes = []
            if notify_emit.emit_refund_partial(store, p, chk, at=at, received=amount):
                codes.append("N29")
            return _result(chk, status="partial", codes=codes)

        if want is RefundCheckReply.NOT_RECEIVED:
            if p is None:
                raise HTTPException(404, f"이용권 없음: {chk.pass_id}")
            steps = follow_up_steps(p)
            detail, dispute = follow_up_detail(p)
            remaining = chk.remaining_amount if chk.remaining_amount is not None else expected
            history = list(chk.history)
            history.append(
                RefundResponseRecord(
                    response=want,
                    at=at,
                    expected_refund_on=chk.expected_refund_on,
                    received_amount=None,
                    remaining_amount=remaining,
                    received_total=chk.received_amount,
                )
            )
            chk = chk.model_copy(
                update={
                    "status": RefundCheckStatus.NOT_RECEIVED,
                    "responded_at": at,
                    "updated_at": at,
                    "next_steps": steps,
                    "next_steps_detail": detail,
                    "installment_dispute": dispute,
                    "expected_refund_amount": expected,
                    "remaining_amount": remaining,
                    "snooze_until": None,
                    "history": history,
                }
            )
            chk = derive_check(chk)
            save_check(store, chk)
            store.record(
                RecordKind.DECIDED,
                "H9 환불 확인: 아직 못 받았어요 → 후속 조치 안내 (A12/A13)",
                case_id,
            )
            return _result(chk, status="follow_up", codes=[])

        # want is LATER — 잘 모르겠어요 · 나중에 (3일 뒤 다시 여쭤봄)
        until = at.astimezone(KST).date() + timedelta(days=LATER_SNOOZE_DAYS)
        history = list(chk.history)
        history.append(
            RefundResponseRecord(
                response=want,
                at=at,
                expected_refund_on=chk.expected_refund_on,
                received_amount=None,
                remaining_amount=chk.remaining_amount,
                received_total=chk.received_amount,
                snooze_until=until,
            )
        )
        chk = chk.model_copy(
            update={
                "status": RefundCheckStatus.LATER,
                "responded_at": at,
                "updated_at": at,
                "next_steps": [],
                "next_steps_detail": [],
                "installment_dispute": None,
                "snooze_until": until,
                "history": history,
            }
        )
        chk = derive_check(chk)
        save_check(store, chk)
        store.record(
            RecordKind.DECIDED,
            f"H9 환불 확인: 잘 모르겠어요 · 나중에 → {until.isoformat()} 다시 여쭤봄",
            case_id,
        )
        return _result(chk, status="snoozed", codes=[])


# ── 다시 요청서 준비 (A12 · H4) ─────────────────────────────────


_ISO_DATE = re.compile(r"(?<!\d)(\d{4})([-./])(\d{1,2})\2(\d{1,2})(?!\d)")
_KR_FULL_DATE = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_KR_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")


def shift_body_date(body: str, old: date, new: date) -> tuple[str, bool]:
    """요청서 본문의 날짜만 old → new로 바꾼다 (ISO·점·슬래시·한글 날짜)."""
    changed = False

    def iso(m: re.Match) -> str:
        nonlocal changed
        try:
            d = date(int(m.group(1)), int(m.group(3)), int(m.group(4)))
        except ValueError:
            return m.group(0)
        if d != old:
            return m.group(0)
        changed = True
        return f"{new.year:04d}{m.group(2)}{new.month:02d}{m.group(2)}{new.day:02d}"

    def kr_full(m: re.Match) -> str:
        nonlocal changed
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return m.group(0)
        if d != old:
            return m.group(0)
        changed = True
        return f"{new.year}년 {new.month}월 {new.day}일"

    def kr_md(m: re.Match) -> str:
        nonlocal changed
        month, day = int(m.group(1)), int(m.group(2))
        if (month, day) != (old.month, old.day):
            return m.group(0)
        changed = True
        return f"{new.month}월 {new.day}일"

    out = _ISO_DATE.sub(iso, body)
    out = _KR_FULL_DATE.sub(kr_full, out)
    out = _KR_MONTH_DAY.sub(kr_md, out)
    return out, changed


@router.post("/cases/{case_id}/re-request", response_model=Draft, status_code=201)
def prepare_re_request(case_id: str, store: Store):
    """이미 보낸 요청서의 날짜만 오늘 기준으로 바꿔 새 초안을 만든다 (A12 '다시 요청서 준비')."""
    case = _case_or_404(store, case_id)
    with store.lock:
        p = store.get_pass(case.pass_id)
        if p is None:
            raise HTTPException(404, f"이용권 없음: {case.pass_id}")
        if p.is_settled():
            return _conflict("already_resolved", "이미 해결된 이용권이에요")
        if store.successor_case(case_id) is not None:
            return _conflict("superseded", "정정·대체된 사건이에요. 새 사건에서 준비해 주세요")
        drafts = store.drafts_of(case)
        sent = [d for d in drafts if d.status in (DraftStatus.MOCK_SENT, DraftStatus.APPROVED)]
        if not sent:
            # 첫 요청서가 아직 승인 전(pending_approval)인지, 아예 없는지 구분해 다음 행동을 문다.
            # 둘 다 정책상 409 no_sent_draft로 막는다(보낸 요청서 없이 다시 요청서 없음).
            first_pending = next(
                (d for d in drafts if d.status is DraftStatus.PENDING_APPROVAL), None
            )
            if first_pending is not None:
                return _conflict(
                    "no_sent_draft",
                    "아직 보낸 요청서가 없어요. 지금 준비된 요청서를 먼저 확인하고 보내 주세요",
                    pending_draft_id=first_pending.draft_id,
                    next_action={
                        "type": "approve_draft",
                        "label": "요청서 확인하고 보내기",
                        "draft_id": first_pending.draft_id,
                        "href": f"/cases/{case_id}",
                    },
                )
            return _conflict(
                "no_sent_draft",
                "보낸 요청서가 없어요. 먼저 요청서를 준비해 보내 주세요",
                next_action={
                    "type": "prepare_draft",
                    "label": "사건에서 요청서 준비하기",
                    "href": f"/cases/{case_id}",
                },
            )
        sent_ids = {d.draft_id for d in sent}
        pending = [
            d
            for d in drafts
            if d.status is DraftStatus.PENDING_APPROVAL and d.supersedes_draft_id in sent_ids
        ]
        if pending:
            return _conflict(
                "pending_draft",
                "이미 다시 준비한 초안이 있어요",
                draft_id=pending[0].draft_id,
            )
        old = max(sent, key=lambda d: d.created_at)
        outbox = {o.draft_id: o for o in store.list_outbox()}
        sent_at = outbox[old.draft_id].saved_at if old.draft_id in outbox else old.created_at
        at = now()
        old_date = sent_at.astimezone(KST).date()
        today = at.astimezone(KST).date()
        body, replaced = shift_body_date(old.body, old_date, today)
        if not replaced:
            # 본문에 날짜가 없으면 요청일 한 줄만 덧붙인다 (같은 내용·오늘 날짜)
            body = f"{body}\n\n요청일: {today.isoformat()}"
        new = old.model_copy(
            update={
                "draft_id": new_id("draft"),
                "body": body,
                "status": DraftStatus.PENDING_APPROVAL,
                # 승인된 본문에서 서버가 날짜만 바꾼 것. 사용자 수정으로 보면 서버가 넣은 오늘
                # 날짜가 '확인되지 않은 사실'로 걸려 승인할 수 없다 (approval/body_check.py)
                "origin": DraftOrigin.WRITER,
                "supersedes_draft_id": old.draft_id,
                "snapshot": snapshot_mod.take(store, case.pass_id, case.notice_id),
                "verified_context": snapshot_mod.verification_context(store, case),
                "verified_at": at,
                "created_at": at,
            },
            deep=True,
        )
        store.save_draft(new)
        case = case.model_copy(update={"draft_ids": [*case.draft_ids, new.draft_id]})
        store.save_case(case)
        store.record(
            RecordKind.EDITED,
            f"{old.draft_id} → {new.draft_id} 다시 요청서 준비 "
            f"(날짜 {old_date.isoformat()} → {today.isoformat()})",
            case_id,
        )
        notify_emit.emit_re_request_draft(store, case, new, today=today.isoformat(), at=at)
    return new
