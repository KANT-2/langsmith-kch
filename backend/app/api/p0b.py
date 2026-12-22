"""P0-B 백로그 핵심 보완 API (2026-12-22).

모든 경로는 세션 저장소(Store) 안에서만 동작한다. 다른 사용자 데이터는 보이지 않는다.
외부 발송·결제·금전 이동 없음. 승인은 기존 개별 승인 경로(/api/drafts/{id}/approve)만 쓴다.
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from app.approval.store import now
from app.config import get_settings
from app.p0b import (
    contract_diff,
    decision_lab,
    impact,
    ocr_guard,
    prevention,
    recovery,
)
from app.p0b import evidence_revalidation as evr
from app.p0b import goal_tools as gt
from app.p0b import preferences_ext as pext

from .deps import Store

router = APIRouter(prefix="/api", tags=["p0b"])


def _err(status: int, code: str, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


# ---------------------------------------------------------------- N01 판단 실험실 쌍대


@router.get("/decision-lab/pairs")
def decision_lab_pairs():
    """N01 동일 입력·사용자별 판단 비교 실험실 쌍대 fixture. 읽기 전용(저장 없음)."""
    return decision_lab.paired_comparison()


# ---------------------------------------------------------------- N02 AI 성과·업무 감소


class ImpactSampleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str
    arm: str
    outcome: str = "completed"
    source: str = "observed"
    started_at: str
    completed_at: str
    errors: int = 0
    user_clicks: int = 0
    note: str | None = None
    sample_id: str | None = None


@router.post("/impact/samples", status_code=201)
def create_impact_sample(body: ImpactSampleIn, store: Store):
    try:
        return impact.add_sample(store, body.model_dump())
    except impact.ImpactError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/impact/samples")
def list_impact_samples(store: Store):
    return {"items": impact.list_samples(store), "total": len(impact.list_samples(store))}


@router.get("/impact/summary")
def impact_summary(store: Store):
    """실측만 집계. 표본이 없으면 수치를 비워 둔 빈 상태를 돌려준다."""
    return impact.summary(store)


# ---------------------------------------------------------------- N08 근거 재검증


class RevalidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = None
    force: bool = False
    interval_days: int | None = Field(default=None, ge=1, le=365)


class EvidenceRefIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    article: str
    quote: str
    source_version: str | None = None
    used_in: dict | None = None


@router.get("/evidence/revalidations")
def evidence_revalidations(store: Store):
    return {"items": evr.list_findings(store), "total": len(evr.list_findings(store))}


@router.get("/evidence/status")
def evidence_status(store: Store):
    settings = get_settings()
    return evr.revalidation_status(store, interval_days=evr.interval_days_from(settings))


@router.post("/evidence/revalidate")
def evidence_revalidate(store: Store, body: RevalidateIn | None = None):
    """정기 재검증 잡을 지금 실행한다 (force=false면 주기 전에는 건너뜀)."""
    settings = get_settings()
    req = body or RevalidateIn()
    out = evr.revalidation_tick(
        store,
        as_of=req.as_of,
        force=req.force,
        interval_days=req.interval_days or evr.interval_days_from(settings),
    )
    return out


@router.post("/evidence/references", status_code=201)
def evidence_register(body: EvidenceRefIn, store: Store):
    try:
        return evr.register_reference(
            store,
            source_id=body.source_id,
            article=body.article,
            quote=body.quote,
            source_version=body.source_version,
            used_in=body.used_in,
        )
    except evr.EvidenceError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/evidence/references/sync")
def evidence_sync(store: Store):
    """저장된 요청서들의 인용을 근거 목록에 등록한다 (재검증 준비)."""
    added = evr.sync_from_store(store)
    return {"added": added, "refs": len(evr.list_refs(store))}


# ---------------------------------------------------------------- 01 OCR 보완


@router.get("/ocr/usage")
def ocr_usage(request: Request, store: Store):
    settings = get_settings()
    override = getattr(request.app.state, "ocr_limits", None)
    limits = ocr_guard.limits_from(settings, override)
    return ocr_guard.ocr_usage(store, as_of=now(), limits=limits)


@router.get("/ocr/capability")
def ocr_capability(request: Request):
    """OCR 엔진 능력 보고서. 실제 호출 없이는 '검증됨'을 참으로 두지 않는다."""
    from app.passes import ocr as ocr_engine

    settings = get_settings()
    override = getattr(request.app.state, "pass_parser", None)
    return ocr_engine.capability_report(settings, override_parser=override)


@router.get("/passes/{pass_id}/ocr-record")
def pass_ocr_record(pass_id: str, store: Store):
    """저장된 OCR 원문·쪽·줄 bbox·조항·필드 좌표·품질·수정이력 전체 (원문은 마스킹만)."""
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    return ocr_guard.get_pass_ocr_record(store, p)


@router.get("/passes/{pass_id}/clauses")
def pass_clauses(pass_id: str, store: Store):
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    return ocr_guard.get_pass_clauses(store, p)


@router.get("/passes/{pass_id}/clauses/verify")
def pass_clauses_verify(pass_id: str, store: Store):
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    return ocr_guard.verify_clause_quotes(store, p)


@router.get("/passes/{pass_id}/versions")
def pass_versions(pass_id: str, store: Store):
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    return {
        "pass_id": pass_id,
        "current_version": p.contract.version,
        "versions": contract_diff.list_versions(store, pass_id),
    }


@router.get("/passes/{pass_id}/versions/compare")
def compare_versions(
    pass_id: str,
    store: Store,
    from_version: int = Query(alias="from"),
    to_version: int = Query(alias="to"),
):
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    out = contract_diff.compare_versions(store, pass_id, from_version, to_version)
    if out.get("error"):
        return JSONResponse(out, status_code=404)
    return out


# ---------------------------------------------------------------- 02 예방


@router.get("/passes/{pass_id}/usage-pace")
def usage_pace(pass_id: str, store: Store, as_of: date | None = None):
    p = store.get_pass(pass_id)
    if p is None:
        return _err(404, "not_found", f"이용권 없음: {pass_id}")
    logs = prevention.usage_logs(store, pass_id)
    return prevention.predict_pace(p, logs, as_of or now().date())


@router.get("/prepay/checklist")
def prepay_checklist(
    request: Request,
    business_name: str | None = None,
    biz_reg_no: str | None = None,
    price: int | None = None,
    months: int | None = None,
    method: str | None = None,
):
    """선결제 전 체크리스트. 사업자번호를 주면 상태 조회 결과(사실)를 함께 보여 준다."""
    biz_status = None
    if biz_reg_no:
        from app.bizstatus.lookup import get_provider

        provider = getattr(request.app.state, "status_provider", None) or get_provider()
        lookup = provider.lookup(biz_reg_no)
        biz_status = lookup.model_dump(mode="json")
    return prevention.build_checklist(
        price=price,
        months=months,
        method=method,
        biz_reg_no=biz_reg_no,
        biz_status=biz_status,
        business_name=business_name,
    )


@router.get("/policies/time-cost")
def time_cost_policy():
    return recovery.time_cost_policy()


# ---------------------------------------------------------------- 03·05 경로·분쟁


@router.get("/cases/{case_id}/recovery-comparison")
def recovery_comparison(
    case_id: str,
    store: Store,
    hourly_value_krw: int | None = Query(default=None, ge=0, le=1_000_000),
):
    try:
        return recovery.recovery_comparison(store, case_id, hourly_value_krw=hourly_value_krw)
    except KeyError:
        return _err(404, "case_not_found", f"사건 없음: {case_id}")


@router.get("/cases/{case_id}/dispute-routes")
def dispute_routes(case_id: str, store: Store):
    try:
        return recovery.dispute_routes(store, case_id)
    except KeyError:
        return _err(404, "case_not_found", f"사건 없음: {case_id}")


# ---------------------------------------------------------------- 03 추천·선호


class RelationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relation: str


@router.get("/loans/{loan_id}/relation")
def get_loan_relation(loan_id: str, store: Store):
    from app.loans import service as loans

    try:
        loans.get_loan(store, loan_id)
    except loans.LoanError:
        return _err(404, "loan_not_found", "차용 약속을 찾지 못했어요")
    return pext.get_relation(store, loan_id)


@router.put("/loans/{loan_id}/relation")
def put_loan_relation(loan_id: str, body: RelationIn, store: Store):
    try:
        return pext.set_relation(store, loan_id, body.relation)
    except pext.RelationError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/loans/{loan_id}/tone-preview")
def loan_tone_preview(loan_id: str, store: Store, tone: str | None = None):
    from app.loans import service as loans

    try:
        return pext.tone_preview(store, loan_id, tone=tone, today=now().date())
    except loans.LoanError:
        return _err(404, "loan_not_found", "차용 약속을 찾지 못했어요")


class RecommendationSettingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/recommendations/setting")
def get_recommendation_setting(store: Store):
    return pext.recommendation_setting(store)


@router.put("/recommendations/setting")
def put_recommendation_setting(body: RecommendationSettingIn, store: Store):
    try:
        return pext.set_recommendation_enabled(store, body.enabled)
    except pext.RelationError as e:
        return _err(e.status, e.code, e.detail)


# ---------------------------------------------------------------- 04 승인 묶음·캘린더


@router.get("/approval-bundles")
def approval_bundles(store: Store):
    bundles = gt.list_bundles(store)
    return {"bundles": bundles, "total": len(bundles), "approve_individually_only": True}


@router.get("/approval-bundles/{bundle_id}")
def approval_bundle_detail(bundle_id: str, store: Store):
    b = gt.get_bundle(store, bundle_id)
    if b is None:
        return _err(404, "bundle_not_found", "승인 묶음을 찾지 못했어요")
    return b


@router.post("/approval-bundles/{bundle_id}/approve-all")
def approval_bundle_approve_all(bundle_id: str, store: Store):
    """일괄 승인은 지원하지 않는다 (개별 승인 계약)."""
    try:
        out = gt.reject_bulk_approve(store, bundle_id)
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail)
    return JSONResponse(out, status_code=409)


@router.get("/goals/{goal_id}/calendar-draft")
def goal_calendar_draft(goal_id: str, store: Store, format: str | None = None):
    try:
        out = gt.calendar_draft(store, goal_id)
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail)
    if format == "ics":
        return PlainTextResponse(
            out["ics"],
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{goal_id}.ics"'},
        )
    return out


# ---------------------------------------------------------------- 05 포기 기준·재계획 묶음·내보내기


class GiveUpCriteriaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    confirmed: bool
    deadline: date | None = None
    max_follow_ups: int | None = None
    stop_below_amount: int | None = None
    no_response_days: int | None = None


@router.get("/goals/{goal_id}/give-up-criteria")
def get_give_up_criteria(goal_id: str, store: Store):
    try:
        return gt.get_give_up_criteria(store, goal_id)
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail)


@router.put("/goals/{goal_id}/give-up-criteria")
def put_give_up_criteria(goal_id: str, body: GiveUpCriteriaIn, store: Store):
    try:
        return gt.set_give_up_criteria(store, goal_id, body.model_dump())
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


class GiveUpEvalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = None


@router.post("/goals/{goal_id}/give-up/evaluate")
def evaluate_give_up(goal_id: str, store: Store, body: GiveUpEvalIn | None = None):
    try:
        return gt.evaluate_give_up(store, goal_id, as_of=(body.as_of if body else None))
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail)


class GiveUpConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept: bool
    version: int | None = None


@router.post("/goals/{goal_id}/give-up/confirm")
def confirm_give_up(goal_id: str, body: GiveUpConfirmIn, store: Store):
    try:
        return gt.confirm_give_up(store, goal_id, accept=body.accept, version=body.version)
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/replan-bundles/dispatch")
def replan_bundle_dispatch(store: Store):
    """재계획 알림 묶음을 지금 만든다 (tick에서도 자동 실행)."""
    return gt.dispatch_replan_bundle(store, as_of=now())


@router.get("/goals/{goal_id}/export")
def goal_export(goal_id: str, store: Store, format: str = "json"):
    if format == "pdf":
        import re

        from app.reports import pdf as report_pdf

        try:
            data, _out = report_pdf.build_pdf(store, goal_id)
        except gt.GoalToolError as e:
            return _err(e.status, e.code, e.detail)
        except report_pdf.PdfFontMissing as e:
            return JSONResponse({"error": "pdf_font_missing", "detail": str(e)}, status_code=500)
        except Exception:  # noqa: BLE001 — 생성 실패를 빈 PDF로 대체하지 않는다
            return JSONResponse(
                {
                    "error": "pdf_generation_failed",
                    "detail": "PDF를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요",
                },
                status_code=500,
            )
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "", goal_id)[:60] or "goal"
        from fastapi import Response

        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="ttedon-record-{safe_id}.pdf"',
                "Content-Length": str(len(data)),
                "Cache-Control": "no-store",
            },
        )
    try:
        out = gt.build_export(store, goal_id)
    except gt.GoalToolError as e:
        return _err(e.status, e.code, e.detail)
    if format == "markdown":
        return PlainTextResponse(
            out["markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{goal_id}-report.md"'},
        )
    if format == "html":
        from fastapi import Response

        return Response(content=out["html"], media_type="text/html; charset=utf-8")
    return out
