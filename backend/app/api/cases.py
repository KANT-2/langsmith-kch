"""사건 · 이용권 · 처리 기록 · 모의 발송함 조회."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.schemas import Case, Draft, OutboxItem, Pass, Record

from .deps import Store

router = APIRouter(prefix="/api", tags=["cases"])


@router.get("/passes", response_model=list[Pass])
def list_passes(store: Store) -> list[Pass]:
    return store.list_passes()


@router.get("/cases", response_model=list[Case])
def list_cases(store: Store, pass_id: str | None = None) -> list[Case]:
    """판단이 끝난 사건 목록 (최근 것이 먼저). 처리 중인 사건은 GET /api/cases/{id}가 202."""
    return store.list_cases(pass_id)


@router.get(
    "/cases/{case_id}",
    response_model=Case,
    responses={202: {"description": '처리 중 {"status": "running"}'}, 500: {}},
)
def get_case(case_id: str, store: Store):
    """처리 중이면 202 {"status":"running"}. 폴링은 2초마다, 200이 오면 멈춘다."""
    if (case := store.get_case(case_id)) is not None:
        return case
    status, detail = store.run_status(case_id) or (None, "")
    if status == "running":
        return JSONResponse({"status": "running", "case_id": case_id}, status_code=202)
    if status == "error":
        return JSONResponse({"status": "error", "detail": detail}, status_code=500)
    raise HTTPException(404, f"사건 없음: {case_id}")


@router.get("/cases/{case_id}/drafts", response_model=list[Draft])
def case_drafts(case_id: str, store: Store) -> list[Draft]:
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(404, f"사건 없음: {case_id}")
    return store.drafts_of(case)


@router.get("/cases/{case_id}/correction-impact")
def correction_impact(case_id: str, store: Store):
    """N06 정정 영향 범위: 이 사건이 대체한 이전 사건에서 무엇이 무효가 됐고 무엇이 그대로인지.

    무관한 사건(다른 이용권·다른 공지)은 건드리지 않았음을 함께 보여 준다. 읽기 전용.
    """
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(404, f"사건 없음: {case_id}")
    prev_id = case.supersedes_case_id
    prev = store.get_case(prev_id) if prev_id else None
    if prev is None:
        return {"case_id": case_id, "is_correction": False}
    old_drafts = store.drafts_of(prev)
    sent = {o.draft_id for o in store.list_outbox()}
    from app.passes.refund_check import get_check
    from app.tasks import lifecycle as lc

    goals = [
        {"goal_id": g["goal_id"], "plan_version": g["plan_version"], "status": g["status"]}
        for g in lc.list_goals(store)
        if prev_id in g.get("case_ids", [])
    ]
    old_check = get_check(store, prev_id)
    others = [
        c.case_id
        for c in store.list_cases()
        if c.case_id not in (case_id, prev_id) and c.pass_id == case.pass_id
    ]
    return {
        "case_id": case_id,
        "is_correction": True,
        "previous_case_id": prev_id,
        "decision": {"before": str(prev.decision.value), "after": str(case.decision.value)},
        "drafts": [
            {
                "draft_id": d.draft_id,
                "route": str(d.route.value),
                "status": str(d.status.value),
                "already_in_mock_outbox": d.draft_id in sent,
            }
            for d in old_drafts
        ],
        "goals_replanned": goals,
        "refund_check": None
        if old_check is None
        else {
            "status": str(old_check.status.value),
            "expected_refund_on": str(old_check.expected_refund_on),
        },
        "untouched_cases_same_pass": others,
    }


@router.get("/records", response_model=list[Record])
def records(store: Store, case_id: str | None = None):
    return store.list_records(case_id)


@router.get("/outbox", response_model=list[OutboxItem])
def outbox(store: Store) -> list[OutboxItem]:
    return store.list_outbox()
