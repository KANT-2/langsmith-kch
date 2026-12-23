"""떼돈 v1.5 최종 고도화 B~H API.

모든 경로는 세션 저장소(Store) 안에서만 동작한다. 외부 발송·결제·금전 이동·실제 배포 없음.
- B 증빙 자동 연결:      /api/evidence-items*, /api/passes/{id}/evidence*
- C 계약 기반 예방 관리: /api/prepay/contract-review, /api/passes/{id}/prevention-plan*
- D 여러 이용권 통합:    /api/portfolio
- E 상대방 답변 후속:    /api/replies*, /api/cases/{id}/followup-request, /api/cases/{id}/settlement
- F 피드백 개인화:       /api/recommendations/feedback*, /api/personalization
- G 월간 리포트:         /api/reports/monthly*
- H 중고 이용권 양수:    /api/transfer-reviews*, /api/transfer-listings* (동네 가상 양도글)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.approval.store import now
from app.config import get_settings
from app.passes import registration as reg
from app.v15 import contract_ops as cops
from app.v15 import evidence_links as ev
from app.v15 import feedback as fb
from app.v15 import monthly_report as mr
from app.v15 import portfolio as pf
from app.v15 import replies as rp
from app.v15 import transfer_nearby as tn
from app.v15 import transfer_review as tr

from .deps import Store

router = APIRouter(prefix="/api", tags=["v15"])


def _err(status: int, code: str, detail: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


def _as_of(value: date | None) -> date:
    return value or now().date()


# ---------------------------------------------------------------- B. 증빙 자동 연결


class EvidenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intake_id: str | None = None
    kind: Literal["contract", "receipt", "sms", "notice", "usage_record"] | None = None
    identifiers: dict[str, Any] | None = None
    filename: str | None = None
    text: str | None = None
    source: str = "manual"


class EvidenceConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pass_id: str | None = None
    case_id: str | None = None


class EvidenceRelinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pass_id: str
    case_id: str | None = None


@router.post("/evidence-items", status_code=201)
def create_evidence(body: EvidenceIn, store: Store):
    if body.intake_id:
        try:
            intake = reg.get_intake(store, body.intake_id)
        except reg.RegistrationError as e:
            return _err(e.status, e.code, e.detail)
        out = ev.register_from_intake(
            store, intake, source=body.source if body.source != "manual" else "upload"
        )
        return out
    if not body.identifiers and not body.text and not body.filename:
        return _err(422, "empty_evidence", "증빙 내용(identifiers·text·filename)이 필요해요")
    out = ev.register_evidence(
        store,
        source=body.source,
        kind=body.kind,
        identifiers=body.identifiers,
        filename=body.filename,
        text=body.text,
    )
    return out


@router.get("/evidence-items")
def list_evidence_items(store: Store, pass_id: str | None = None):
    items = ev.list_evidence(store, pass_id=pass_id)
    return {"items": items, "count": len(items)}


@router.get("/evidence-items/{evidence_id}")
def get_evidence_item(evidence_id: str, store: Store):
    try:
        return ev.get_evidence(store, evidence_id)
    except ev.EvidenceError as e:
        return _err(e.status, e.code, e.detail)


@router.post("/evidence-items/{evidence_id}/confirm")
def confirm_evidence_item(evidence_id: str, store: Store, body: EvidenceConfirmIn | None = None):
    body = body or EvidenceConfirmIn()
    try:
        return ev.confirm_evidence(store, evidence_id, pass_id=body.pass_id, case_id=body.case_id)
    except ev.EvidenceError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/evidence-items/{evidence_id}/relink")
def relink_evidence_item(evidence_id: str, body: EvidenceRelinkIn, store: Store):
    try:
        return ev.relink_evidence(store, evidence_id, pass_id=body.pass_id, case_id=body.case_id)
    except ev.EvidenceError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/evidence-items/{evidence_id}/unlink")
def unlink_evidence_item(evidence_id: str, store: Store):
    try:
        return ev.unlink_evidence(store, evidence_id)
    except ev.EvidenceError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.get("/passes/{pass_id}/evidence")
def pass_evidence(pass_id: str, store: Store):
    if store.get_pass(pass_id) is None:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")
    return ev.evidence_for_pass(store, pass_id)


@router.get("/passes/{pass_id}/evidence-recheck")
def pass_evidence_recheck(pass_id: str, store: Store):
    if store.get_pass(pass_id) is None:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")
    return ev.get_recheck(store, pass_id)


# ---------------------------------------------------------------- C. 계약 기반 예방 관리


class ContractReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = None
    clauses: list[dict[str, Any]] | None = None
    business_name: str | None = None
    biz_reg_no: str | None = None
    price: int | None = Field(default=None, ge=0)
    method: str | None = None
    months: int | None = Field(default=None, ge=2, le=60)
    paid_count: int = Field(default=0, ge=0)
    signed_on: date | None = None
    expires_on: date | None = None
    as_of: date | None = None
    save: bool = True


class RecomputeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: date | None = None
    notify: bool = True
    grounds: list[int] | None = None


@router.post("/prepay/contract-review", status_code=201)
def prepay_contract_review(body: ContractReviewIn, store: Store):
    """계약 체결 전 검토 흐름 (등록 전). 조항·불리·법령·할부 요건만 본다."""
    if not body.text and not body.clauses:
        return _err(422, "empty_contract", "계약서 원문(text) 또는 조항(clauses)이 필요해요")
    return cops.review_before_signing(
        store,
        clauses=body.clauses,
        text=body.text,
        business_name=body.business_name,
        biz_reg_no=body.biz_reg_no,
        price=body.price,
        method=body.method,
        months=body.months,
        paid_count=body.paid_count,
        signed_on=body.signed_on,
        expires_on=body.expires_on,
        as_of=body.as_of,
        save=body.save,
    )


@router.get("/passes/{pass_id}/prevention-plan")
def pass_prevention_plan(
    pass_id: str,
    store: Store,
    as_of: date | None = None,
    grounds: Annotated[list[int] | None, Query()] = None,
):
    try:
        return cops.get_plan(store, pass_id, as_of=_as_of(as_of), grounds=grounds)
    except cops.ContractError as e:
        return _err(e.status, e.code, e.detail)


@router.post("/passes/{pass_id}/prevention-plan/recompute")
def pass_prevention_recompute(pass_id: str, body: RecomputeIn | None, store: Store):
    body = body or RecomputeIn()
    try:
        return cops.recompute(
            store, pass_id, as_of=body.as_of, notify=body.notify, grounds=body.grounds
        )
    except cops.ContractError as e:
        return _err(e.status, e.code, e.detail)


# ---------------------------------------------------------------- D. 여러 이용권·개인 일정


class PortfolioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: date | None = None
    calendar_events: list[dict[str, Any]] | None = None
    availability: list[dict[str, Any]] | None = None
    save: bool = True


@router.post("/portfolio")
def portfolio_analyze(body: PortfolioIn | None, store: Store):
    body = body or PortfolioIn()
    return pf.analyze(
        store,
        as_of=body.as_of,
        calendar_events=body.calendar_events,
        availability=body.availability,
        save=body.save,
    )


@router.get("/portfolio")
def portfolio_get(store: Store):
    """저장된 마지막 계산이 있으면 돌려주고, 없으면 일정 입력 없이 계산한다."""
    hit = pf.latest(store)
    if hit.get("present", True) and hit.get("signature"):
        return {"stored": hit, "items": None}
    return pf.analyze(store, save=False)


# ---------------------------------------------------------------- E. 상대방 답변 후속


class ThreadLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str = Field(min_length=1, max_length=200)
    case_id: str | None = None
    pass_id: str | None = None
    goal_id: str | None = None


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: str = Field(min_length=1, max_length=200)
    thread_id: str | None = None
    case_id: str | None = None
    sender: str = ""
    subject: str = ""
    authentication_results: str | None = None
    text: str = ""
    source_trust: Literal["user_confirmed"] | None = None
    at: datetime | None = None


class ReplyConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = True
    amount: int | None = Field(default=None, gt=0)
    new_date: date | None = None


@router.post("/replies/threads", status_code=201)
def link_reply_thread(body: ThreadLinkIn, store: Store):
    try:
        return rp.link_thread(
            store,
            thread_id=body.thread_id,
            case_id=body.case_id,
            pass_id=body.pass_id,
            goal_id=body.goal_id,
        )
    except rp.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.get("/replies/threads/{thread_id}")
def get_reply_thread(thread_id: str, store: Store):
    link = rp.get_thread_link(store, thread_id)
    if link is None:
        return _err(404, "thread_not_linked", "연결되지 않은 스레드예요")
    return link


@router.get("/replies/connector-status")
def replies_connector_status(store: Store):
    return rp.connector_state(store)


@router.post("/replies", status_code=201)
def create_reply(body: ReplyIn, store: Store):
    try:
        return rp.assess_reply(
            store,
            message_id=body.message_id,
            thread_id=body.thread_id,
            case_id=body.case_id,
            sender=body.sender,
            subject=body.subject,
            authentication_results=body.authentication_results,
            text=body.text,
            source_trust=body.source_trust,
            at=body.at,
        )
    except rp.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.get("/replies")
def list_replies(store: Store, case_id: str | None = None):
    rows = rp.list_replies(store, case_id=case_id)
    return {"items": rows, "count": len(rows)}


@router.get("/replies/{message_id}")
def get_reply(message_id: str, store: Store):
    try:
        return rp.get_reply(store, message_id)
    except rp.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/replies/{message_id}/confirm")
def confirm_reply(message_id: str, store: Store, body: ReplyConfirmIn | None = None):
    body = body or ReplyConfirmIn()
    try:
        return rp.confirm_reply(
            store,
            message_id,
            confirm=body.confirm,
            amount=body.amount,
            new_date=body.new_date,
        )
    except rp.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.post("/cases/{case_id}/followup-request", status_code=201)
def case_followup_request(case_id: str, store: Store):
    try:
        return rp.prepare_followup(store, case_id)
    except rp.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


@router.get("/cases/{case_id}/settlement")
def case_settlement(case_id: str, store: Store):
    if store.get_case(case_id) is None:
        return _err(404, "case_not_found", f"사건 없음: {case_id}")
    return rp.plan_basis(store, case_id)


# ---------------------------------------------------------------- F. 피드백 개인화


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recommendation_id: str = Field(min_length=1, max_length=200)
    pass_id: str = Field(min_length=1, max_length=120)
    kind: str = "deadline_action"
    action: Literal["accepted", "rejected", "edited"]
    edited_value: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=300)


class PersonalizationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.post("/recommendations/feedback", status_code=201)
def create_recommendation_feedback(body: FeedbackIn, store: Store):
    try:
        return fb.record_feedback(
            store,
            recommendation_id=body.recommendation_id,
            pass_id=body.pass_id,
            kind=body.kind,
            action=body.action,
            edited_value=body.edited_value,
            note=body.note,
        )
    except fb.FeedbackError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/recommendations/feedback")
def recommendation_feedback_summary(store: Store):
    return fb.feedback_summary(store)


@router.get("/recommendations/feedback/{recommendation_id}")
def get_recommendation_feedback(recommendation_id: str, store: Store):
    hit = store.get_doc(fb.FEEDBACK, recommendation_id)
    if hit is None:
        return _err(404, "feedback_not_found", "피드백 기록이 없어요")
    return dict(hit[1])


@router.get("/personalization")
def get_personalization(store: Store):
    return fb.personalization_setting(store)


@router.put("/personalization")
def put_personalization(body: PersonalizationIn, store: Store):
    return fb.set_personalization(store, body.enabled)


# ---------------------------------------------------------------- G. 월간 리포트


class MonthlyMonthIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str | None = None
    as_of: date | None = None


@router.post("/reports/monthly/generate", status_code=201)
def generate_monthly_report(store: Store, body: MonthlyMonthIn | None = None):
    body = body or MonthlyMonthIn()
    try:
        return mr.build_report(store, month=body.month, as_of=body.as_of, save=True)
    except mr.ReportError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/reports/monthly")
def list_monthly_reports(store: Store):
    rows = mr.list_reports(store)
    return {"items": rows, "count": len(rows)}


@router.get("/reports/monthly/{month}")
def get_monthly_report(month: str, store: Store, as_of: date | None = None):
    try:
        mr.parse_month(month)
        hit = store.get_doc(mr.MONTHLY_REPORT, month)
        if hit is not None:
            return dict(hit[1])
        return mr.build_report(store, month=month, as_of=as_of, save=True)
    except mr.ReportError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/reports/monthly/{month}/pdf")
def download_monthly_report_pdf(month: str, store: Store, as_of: date | None = None):
    try:
        data, report = mr.report_pdf(store, month, as_of=as_of)
    except mr.ReportError as e:
        return _err(e.status, e.code, e.detail)
    except Exception as e:  # noqa: BLE001 — 폰트·생성 실패도 상태 코드로
        return _err(500, "pdf_generation_failed", f"PDF를 만들지 못했어요 ({type(e).__name__})")
    filename = f"ttedon-monthly-{month}.pdf"
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Report-Month": report.get("month", month),
        },
    )


# ---------------------------------------------------------------- H. 중고 이용권 양수 검토


class TransferReviewIn(BaseModel):
    role: Literal["buyer", "seller"] = "buyer"
    situation: Literal[
        "normal", "closed", "refused", "business_transfer", "refund", "unreachable", "interrupted"
    ] = "normal"
    payment_stage: Literal["none", "partial", "full", "unknown"] | None = None
    registered: bool | None = None
    payment_made: bool | None = None
    listing_only: bool = False
    model_config = ConfigDict(extra="forbid")
    pass_id: str | None = None
    payload: dict[str, Any] | None = None
    seller_name: str | None = None
    seller_is_contract_member: bool | None = None
    business_consent_confirmed: bool | None = None
    as_of: date | None = None
    save: bool = True


@router.post("/transfer-reviews", status_code=201)
def create_transfer_review(body: TransferReviewIn, request: Request, store: Store):
    if not body.pass_id and not body.payload:
        return _err(422, "empty_review", "pass_id 또는 양도받을 이용권 정보(payload)가 필요해요")
    provider = getattr(request.app.state, "status_provider", None)
    as_of = body.as_of or getattr(request.app.state, "status_as_of", None)
    try:
        return tr.review(
            store,
            role=body.role,
            situation=body.situation,
            listing_only=body.listing_only,
            payment_made=body.payment_made,
            payment_stage=body.payment_stage,
            registered=body.registered,
            pass_id=body.pass_id,
            payload=body.payload,
            seller_name=body.seller_name,
            seller_is_contract_member=body.seller_is_contract_member,
            business_consent_confirmed=body.business_consent_confirmed,
            status_provider=provider,
            as_of=as_of,
            save=body.save,
        )
    except tr.TransferError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/transfer-reviews")
def list_transfer_reviews(store: Store):
    rows = tr.list_reviews(store)
    return {"items": rows, "count": len(rows)}


@router.get("/transfer-reviews/{review_id}")
def get_transfer_review(review_id: str, store: Store):
    try:
        return tr.get_review(store, review_id)
    except tr.TransferError as e:
        return _err(e.status, e.code, e.detail)


# ---------------------------------------------------------------- H-2. 동네 양도·양수 (가상 양도글)


@router.get("/transfer-listings")
def list_transfer_listings(
    store: Store,
    gu: str | None = None,
    dong: str | None = None,
    category: tn.Category | None = None,
    side: tn.Side | None = None,
    pass_id: str | None = None,
    as_of: date | None = None,
):
    """동네 가상 양도글 (읽기 전용). 같은 동 → 같은 구 → 다른 구 순. 거래·연락 기능 없음."""
    try:
        defaults = None
        if pass_id:
            area = tn.area_of_pass(store, pass_id)
            if area:
                p_gu, p_dong, p_cat = area
                defaults = {"gu": p_gu, "dong": p_dong, "category": p_cat}
                if not gu and not dong:
                    gu, dong = p_gu, p_dong
                category = category or p_cat  # type: ignore[assignment]
        gu, dong = tn.resolve_area(gu, dong)
        rows = tn.search(
            tn.load_listings(tn.listings_path(get_settings())),
            gu=gu,
            dong=dong,
            category=category,
            side=side,
            as_of=_as_of(as_of),
        )
    except tn.NearbyError as e:
        return _err(e.status, e.code, e.detail)
    return {
        "items": rows,
        "count": len(rows),
        "filters": {"gu": gu, "dong": dong, "category": category, "side": side},
        "defaults_from_pass": defaults,
        "regions": tn.regions_payload(),
        "categories": list(tn.CATEGORIES),
        "demo": True,
        "note": tn.NOTE,
        "read_only": True,
    }


@router.get("/transfer-listings/{listing_id}")
def get_transfer_listing(listing_id: str, store: Store, as_of: date | None = None):
    try:
        rows = tn.load_listings(tn.listings_path(get_settings()))
    except tn.NearbyError as e:
        return _err(e.status, e.code, e.detail)
    for row in rows:
        if row.listing_id == listing_id:
            return tn.describe(row, gu=None, dong=None, as_of=_as_of(as_of))
    return _err(404, "listing_not_found", "양도글을 찾지 못했어요. 목록에서 다시 골라 주세요.")
