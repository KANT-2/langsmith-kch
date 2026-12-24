"""H9 환불 예정일 기록 저장소 도우미 (문서 종류 'refund_check', 사건 하나당 하나).

- REFUND_CHECK: RefundCheck 문서 (doc_id = case_id)
- REFUND_SEEN: 이미 만든 확인 요청 키 (중복 0건)
- 정정·대체된 사건 정리: 대기 중 확인을 새 사건으로 옮기거나(환불 경로가 있는 사건)
  SUPERSEDED로 접는다(폐업 취소 정정처럼 환불 사건이 아닌 경우)
- run_refund_checks: POST /api/passes/refund-checks 와 스케줄러 tick이 함께 쓰는 실행기
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from app.approval.store import InMemoryStore, now
from app.events.deadline import KST
from app.events.refund_check import CheckEvent, awaits_due_date, check_refund_checks
from app.schemas import RecordKind, RefundCheck, RefundCheckStatus, Route

REFUND_CHECK = "refund_check"
REFUND_SEEN = "refund_seen"
EVENTS = "events"


def derive_check(chk: RefundCheck) -> RefundCheck:
    """화면 계약용 서버 계산값: 진행률(progress_pct)과 다음 확인일(next_check_on).

    - progress_pct: RECEIVED면 100. 그 외에는 최초 예상액(expected_refund_amount)과
      누적 수령액(received_amount)이 모두 알려진 경우에만 floor(받은/예상*100).
      예상액을 모르거나 받은 기록이 없으면 None (0으로 채우지 않는다).
    - next_check_on: WAITING이면 expected_refund_on(그날이 지나면 확인을 여쭤봄),
      예정일 전에 일부만 받은 PARTIAL도 같다. LATER면 snooze_until(다시 여쭤볼 날).
      그 외에는 아직 정해진 다음 확인일이 없어 None.
    """
    if chk.status is RefundCheckStatus.RECEIVED:
        pct: int | None = 100
    elif (
        chk.expected_refund_amount is not None
        and chk.expected_refund_amount > 0
        and chk.received_amount is not None
    ):
        pct = min(100, (chk.received_amount * 100) // chk.expected_refund_amount)
    else:
        pct = None
    if chk.status is RefundCheckStatus.WAITING or awaits_due_date(chk):
        nxt: date | None = chk.expected_refund_on
    elif chk.status is RefundCheckStatus.LATER:
        nxt = chk.snooze_until
    else:
        nxt = None
    return chk.model_copy(update={"progress_pct": pct, "next_check_on": nxt})


def get_check(store: InMemoryStore, case_id: str) -> RefundCheck | None:
    hit = store.get_doc(REFUND_CHECK, case_id)
    if hit is None:
        return None
    try:
        return derive_check(RefundCheck.model_validate(hit[1]))
    except Exception:  # 깨진 문서는 없는 것으로 본다
        return None


def list_checks(store: InMemoryStore) -> list[RefundCheck]:
    out: list[RefundCheck] = []
    with store.lock:
        rows = store.list_docs(REFUND_CHECK)
    for _, _, body in rows:
        try:
            out.append(derive_check(RefundCheck.model_validate(body)))
        except Exception:  # 깨진 문서는 무시 (다른 환불 건이 계속 돌도록)
            continue
    return sorted(out, key=lambda c: c.case_id)


def save_check(store: InMemoryStore, check: RefundCheck) -> None:
    check = derive_check(check)
    with store.lock:
        store.put_doc(REFUND_CHECK, check.case_id, check.model_dump(mode="json"))


def delete_check(store: InMemoryStore, case_id: str) -> bool:
    with store.lock:
        return store.delete_doc(REFUND_CHECK, case_id)


def reconcile_superseded_checks(
    store: InMemoryStore, *, now_fn: Callable[[], datetime] = now
) -> dict:
    """정정·대체된 사건의 환불 확인을 새 사건으로 옮기거나 접는다.

    - 새 사건에 환불 경로(routes)가 있고 확인 문서가 없으면 예정일·이력을 옮긴다
    - 아니면(폐업 취소 정정처럼 환불할 사건이 아니면) SUPERSEDED로 접는다
    - 이미 받았어요(RECEIVED)로 끝난 확인은 건드리지 않는다
    """
    moved: list[str] = []
    closed: list[str] = []
    with store.lock:
        for chk in list_checks(store):
            succ = store.successor_case(chk.case_id)
            if succ is None or chk.status is RefundCheckStatus.RECEIVED:
                continue
            at = now_fn()
            if succ.routes and get_check(store, succ.case_id) is None:
                route = (
                    chk.route
                    if chk.route in succ.routes
                    else (Route.BUSINESS if Route.BUSINESS in succ.routes else succ.routes[0])
                )
                moved_check = chk.model_copy(
                    update={
                        "case_id": succ.case_id,
                        "pass_id": succ.pass_id,
                        "route": route,
                        "status": RefundCheckStatus.WAITING,
                        "checked_event_id": None,
                        "checked_on": None,
                        "checked_at": None,
                        "snooze_until": None,
                        "reask_count": 0,
                        "updated_at": at,
                    }
                )
                save_check(store, moved_check)
                delete_check(store, chk.case_id)
                moved.append(chk.case_id)
            else:
                save_check(
                    store,
                    chk.model_copy(
                        update={"status": RefundCheckStatus.SUPERSEDED, "updated_at": at}
                    ),
                )
                closed.append(chk.case_id)
    return {"moved": moved, "closed": closed}


def _next_seq(store: InMemoryStore) -> Callable[[], int]:
    seq = 0
    with store.lock:
        for _doc_id, _version, body in store.list_docs(EVENTS):
            value = body.get("sequence")
            if isinstance(value, int) and value > seq:
                seq = value

    def nxt() -> int:
        nonlocal seq
        seq += 1
        return seq

    return nxt


def run_refund_checks(
    store: InMemoryStore,
    *,
    as_of: datetime,
    replay_id: str | None = None,
    now_fn: Callable[[], datetime] = now,
) -> list[CheckEvent]:
    """정정 정리 → 새 확인 요청 이벤트 생성 → check 상태 갱신·seen 저장 (store.lock 안)."""
    if as_of.tzinfo is None:
        raise ValueError("as_of는 시간대가 있어야 함")
    reconcile_superseded_checks(store, now_fn=now_fn)
    seen = {doc_id for doc_id, _, _ in store.list_docs(REFUND_SEEN)}
    before_seen = set(seen)
    checks = list_checks(store)
    superseded_ids = {
        c.case_id for c in checks if c.case_id == "" or store.successor_case(c.case_id) is not None
    }
    events = check_refund_checks(
        store.list_passes(),
        checks,
        as_of,
        seen,
        _next_seq(store),
        replay_id=replay_id,
        now=now_fn,
        superseded_case_ids=superseded_ids,
    )
    today = as_of.astimezone(KST).date()
    for item in events:
        if store.get_doc(EVENTS, item.event.event_id) is None:
            store.put_doc(
                EVENTS,
                item.event.event_id,
                item.event.model_dump(mode="json"),
                expected_version=0,
            )
        chk = item.check
        at = now_fn()
        updated = chk.model_copy(
            update={
                "status": RefundCheckStatus.WAITING,
                "checked_event_id": item.event.event_id,
                "checked_on": today,
                "checked_at": at,
                "updated_at": at,
                "snooze_until": None,
                "reask_count": chk.reask_count + 1 if item.round_no > 0 else chk.reask_count,
            }
        )
        save_check(store, updated)
        # 처리 기록 (12/21 P0 r6). 이벤트는 중복 방지 키로 한 번만 만들어지므로 기록도 한 번
        again = f" ({item.round_no}번째 다시 여쭘)" if item.round_no > 0 else ""
        store.record(
            RecordKind.DECIDED,
            f"H9 환불 예정일({chk.expected_refund_on.isoformat()}) 경과 → 받았는지 여쭤봄{again}",
            chk.case_id,
        )
    for key in seen - before_seen:
        store.put_doc(REFUND_SEEN, key, {"seen": True})
    return events
