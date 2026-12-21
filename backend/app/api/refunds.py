"""H9 환불 예정일 경과 확인 API (떼돈_v1.5_PM반영.html H9 · S17 · 알림 N28).

- PUT  /api/cases/{case_id}/refund-plan  {"expected_refund_on": "2026-12-25", "route": "business"}
    발송·진행 중인 선결제 환불 사건에 예정일을 기록한다 (GET으로 조회)
- POST /api/passes/refund-checks  {"as_of": "…", "replay_id": null}
    as_of 기준 예정일이 지났는데 입금 확인 기록이 없으면 H9 확인 요청 이벤트
    (EventKind.PREPAY_REFUND_CHECK)를 만든다. 알림함에 N28 '환불 예정일이 지났어요'로 보인다
- GET  /api/passes/refund-checks → {"seen": [키…]}
- POST /api/cases/{case_id}/refund-check  {"response": "received" | "not_received", "at": null}
    received → 환불 받았어요: REFUND_RECEIVED 해결 기록 + status received (해결 완료 · 이후 SILENT)
    not_received → 아직 못 받았어요: status not_received + A12 후속 조치(next_steps)
"""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.approval.store import KST, now
from app.events.refund_check import check_refund_checks, follow_up_steps
from app.passes.refund_check import (
    REFUND_SEEN,
    REFUND_SEQ,
    get_check,
    list_checks,
    save_check,
)
from app.schemas import (
    RecordKind,
    RefundCheck,
    RefundCheckReply,
    RefundCheckStatus,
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
    at: AwareDatetime | None = None  # 응답 시각. 비우면 지금(KST)


def _conflict(code: str, detail: str) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail}, status_code=409)


def _case_or_404(store, case_id: str):
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(404, f"사건 없음: {case_id}")
    return case


def _next_seq(store) -> int:
    hit = store.get_doc(REFUND_SEQ, "_seq")
    n = (hit[1].get("n", 0) if hit else 0) + 1
    store.put_doc(REFUND_SEQ, "_seq", {"n": n})
    return n


@router.put("/cases/{case_id}/refund-plan", response_model=RefundCheck)
def put_refund_plan(case_id: str, body: RefundPlanIn, store: Store):
    """환불 예정일 기록. 이미 응답한 사건·해결된 이용권·요청서 없는 사건은 409."""
    case = _case_or_404(store, case_id)
    if not case.routes:
        return _conflict(
            "not_refund_case", "환불을 진행 중인 사건이 아니에요 (요청서 경로가 없는 사건)"
        )
    p = store.get_pass(case.pass_id)
    if p is None:
        raise HTTPException(404, f"이용권 없음: {case.pass_id}")
    if p.is_settled():
        return _conflict("already_resolved", "이미 해결된 이용권이에요")
    with store.lock:
        cur = get_check(store, case_id)
        if cur is not None and cur.status is RefundCheckStatus.RECEIVED:
            return _conflict("already_answered", "이미 환불 수령 여부를 응답한 사건이에요")
        at = now()
        route = body.route or (Route.BUSINESS if Route.BUSINESS in case.routes else case.routes[0])
        checked_event_id = cur.checked_event_id if cur else None
        checked_on = cur.checked_on if cur else None
        checked_at = cur.checked_at if cur else None
        if cur is not None and (
            cur.expected_refund_on != body.expected_refund_on
            or cur.status is not RefundCheckStatus.WAITING
        ):
            # 예정일이 바뀌면 지난 확인은 지우고 새 예정일로 다시 점검한다 (키에 예정일이 들어감)
            checked_event_id, checked_on, checked_at = None, None, None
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
        )
        save_check(store, check)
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
    """예정일이 지난 환불 건에 H9 확인 요청 이벤트를 만든다 (중복 키는 다시 만들지 않음)."""
    as_of = (body.as_of if body is not None else None) or now()
    replay_id = body.replay_id if body is not None else None
    with store.lock:
        seen = {doc_id for doc_id, _, _ in store.list_docs(REFUND_SEEN)}
        before_seen = set(seen)
        events = check_refund_checks(
            store.list_passes(),
            [c for c in list_checks(store) if store.successor_case(c.case_id) is None],
            as_of,
            seen,
            lambda: _next_seq(store),
            replay_id=replay_id,
            now=now,
        )
        for key in seen - before_seen:
            store.put_doc(REFUND_SEEN, key, {"seen": True})
        today = as_of.astimezone(KST).date()
        for ev in events:
            case_id = ev.source_ref.split(":")[3]
            chk = get_check(store, case_id)
            if chk is None:
                continue
            at = now()
            save_check(
                store,
                chk.model_copy(
                    update={
                        "checked_event_id": ev.event_id,
                        "checked_on": today,
                        "checked_at": at,
                        "updated_at": at,
                    }
                ),
            )
    return {
        "as_of": as_of.isoformat(),
        "count": len(events),
        "events": [e.model_dump(mode="json") for e in events],
    }


@router.get("/passes/refund-checks")
def list_refund_seen(store: Store):
    """지금까지 점검한 환불 예정일 키 목록 (확인용)."""
    return {"seen": [doc_id for doc_id, _, _ in store.list_docs(REFUND_SEEN)]}


def _result(chk: RefundCheck, *, resolved: bool) -> dict:
    return {
        "case_id": chk.case_id,
        "pass_id": chk.pass_id,
        "expected_refund_on": chk.expected_refund_on.isoformat(),
        "response": chk.status.value,
        "status": "resolved" if resolved else "follow_up",
        "silent_after": resolved,  # 받았어요 → 해결 완료, 다음 소식은 SILENT
        "next_steps": chk.next_steps,
        "responded_at": chk.responded_at.isoformat() if chk.responded_at else None,
    }


@router.post("/cases/{case_id}/refund-check")
def respond_refund_check(case_id: str, body: RefundCheckIn, store: Store):
    """H9 응답 — '받았어요'(received) / '아직 못 받았어요'(not_received)."""
    _case_or_404(store, case_id)
    with store.lock:
        chk = get_check(store, case_id)
        if chk is None:
            return _conflict("no_refund_plan", "환불 예정일이 기록되지 않은 사건이에요")
        if chk.checked_event_id is None:
            return _conflict("not_due", "아직 예정일이 지나지 않아 확인을 여쭤보지 않았어요")
        if body.response is RefundCheckReply.SNOOZE:
            if chk.status is not RefundCheckStatus.WAITING:
                return _conflict("already_answered", "이미 응답한 확인 요청이에요")
            at = body.at or now()
            chk = chk.model_copy(
                update={
                    "snoozed_until": at + timedelta(days=3),
                    "checked_event_id": None,
                    "checked_on": None,
                    "checked_at": None,
                    "updated_at": at,
                }
            )
            save_check(store, chk)
            return {**_result(chk, resolved=False), "response": "snooze"}
        want = RefundCheckStatus(body.response.value)
        if chk.status is RefundCheckStatus.RECEIVED:
            if want is RefundCheckStatus.RECEIVED:
                return _result(chk, resolved=True)  # 두 번 눌러도 같은 결과
            return _conflict("already_resolved", "이미 환불을 받았다고 확인한 사건이에요")
        at = body.at or now()
        p = store.get_pass(chk.pass_id)
        if want is RefundCheckStatus.RECEIVED:
            if p is not None and not any(
                r.kind is ResolutionKind.REFUND_RECEIVED for r in p.resolutions
            ):
                # '받았어요' → 해결 기록. 이후 이 이용권의 소식은 사전 확인에서 SILENT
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
            chk = chk.model_copy(
                update={
                    "status": RefundCheckStatus.RECEIVED,
                    "responded_at": at,
                    "updated_at": at,
                    "next_steps": [],
                }
            )
            save_check(store, chk)
            store.record(
                RecordKind.DECIDED,
                "H9 환불 확인: 받았어요 → 해결 완료 (이후 소식은 조용히 넘김)",
                case_id,
            )
            return _result(chk, resolved=True)
        # 아직 못 받았어요 → A12 후속 조치
        steps = follow_up_steps(p) if p is not None else []
        chk = chk.model_copy(
            update={
                "status": want,
                "responded_at": at,
                "updated_at": at,
                "next_steps": steps,
            }
        )
        save_check(store, chk)
        store.record(RecordKind.DECIDED, "H9 환불 확인: 아직 못 받았어요 → 후속 조치 안내", case_id)
        return _result(chk, resolved=False)
