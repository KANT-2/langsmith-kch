"""이용권 등록·조회·수정·사용량·문서 인식 (Wave 1 / 05).

- POST   /api/passes                        직접 입력 등록
- GET    /api/passes/{pass_id}              단건 조회
- PATCH  /api/passes/{pass_id}    계약·결제·사업자·사용량 부분 수정
  expected_version이 지금 버전과 다르면 409 stale
- POST   /api/passes/{pass_id}/usage        사용량 기록 (0 미만·총 횟수 초과 방지)
- POST   /api/passes/intake/uploads         이미지/PDF 업로드 → 추출 초안
- POST   /api/passes/intake/{id}/confirm    초안(+수정값) 확정 → Pass 저장
"""

from typing import Annotated, Literal

from fastapi import APIRouter, File, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.approval.store import new_id, now
from app.config import get_settings
from app.p0b import contract_diff, ocr_guard, prevention
from app.passes import ocr
from app.passes import registration as reg
from app.schemas import (
    IntakeConfirmIn,
    Pass,
    PassCreate,
    PassPatch,
    RecordKind,
    Resolution,
    ResolutionKind,
    Route,
    UsageRecordIn,
)

from .deps import Store

router = APIRouter(prefix="/api", tags=["passes"])


def _fail(e: reg.RegistrationError) -> JSONResponse:
    return JSONResponse({"error": e.code, "detail": e.detail, **e.extra}, status_code=e.status)


def _emit_registered(
    store, p: Pass, *, missing: list[str] | None = None, warning: str | None = None
) -> None:
    """N01 등록 완료 · N02 계약 정보 확인 (Wave 3 카탈로그 연결)."""
    from app.notifications import emit

    emit.emit_pass_registered(store, p, missing=missing, warning=warning)


def _still_missing(p: Pass, keys: list[str]) -> list[str]:
    """인식 초안에서 비어 있던 항목 중 확정된 이용권에도 아직 비어 있는 것만."""
    data = p.model_dump(mode="json")
    out = []
    for key in keys:
        node = data
        ok = True
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                ok = False
                break
            node = node[part]
        if ok and node is None:
            out.append(key)
    return out


@router.post("/passes", status_code=201, response_model=Pass)
def create_pass(body: PassCreate, store: Store):
    try:
        p = reg.create_pass(store, body)
    except reg.RegistrationError as e:
        return _fail(e)
    contract_diff.save_snapshot(store, p)
    _emit_registered(store, p)
    return p


@router.post("/passes/intake/uploads", status_code=201)
async def upload_intake(request: Request, store: Store, file: Annotated[UploadFile, File()]):
    """multipart 파일 1개. 크기·확장자·MIME 검증 뒤 초안만 저장한다 (원본 파일 저장 안 함)."""
    settings = get_settings()
    max_bytes = int(getattr(request.app.state, "max_upload_bytes", settings.max_upload_bytes))
    data = await file.read(max_bytes + 1)
    try:
        filename, content_type = ocr.validate_upload(
            file.filename, file.content_type, data, max_bytes
        )
    except ocr.UploadRejected as e:
        return JSONResponse({"error": e.code, "detail": e.detail}, status_code=e.status)
    parser = getattr(request.app.state, "pass_parser", None) or ocr.make_parser(settings)
    # 01-12 OCR 비용 한도: 유료 Vision 호출만 한도 안에서 차감. 넘으면 429
    charged = ocr_guard.is_paid_parser(parser)
    ocr_limits = ocr_guard.limits_from(settings, getattr(request.app.state, "ocr_limits", None))
    if charged:
        try:
            ocr_guard.reserve_ocr_call(store, as_of=now(), limits=ocr_limits)
        except ocr_guard.OcrBudgetExceeded as e:
            return JSONResponse(
                {"error": e.code, "kind": e.kind, "detail": e.detail},
                status_code=e.status,
                headers={"Retry-After": str(e.retry_after)},
            )
    parsed = parser.parse(data, content_type, filename)
    # 01-04 쪽·조항 보존 + 01-11 개인정보 마스킹 (원문은 마스킹한 것만 저장)
    source, draft = ocr_guard.build_source_record(
        text=parsed.text, draft=parsed.fields, parser=parsed.parser
    )
    intake = {
        "intake_id": new_id("intake"),
        "status": "draft",
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(data),
        "parser": parsed.parser,
        "draft": draft,
        "extracted": draft,
        "missing_fields": ocr.missing_fields(draft),
        "warnings": parsed.warnings,
        "text_preview": (source["source_text_masked"] or "")[:2000],
        "pages": source["pages"],
        "page_count": source["page_count"],
        "page_source": source["page_source"],
        "clauses": source["clauses"],
        "source_text_masked": source["source_text_masked"],
        "source_text_sha256": source["source_text_sha256"],
        "privacy": source["privacy"],
        "ocr": {
            "charged": charged,
            "day_limit": ocr_limits["daily"],
            "month_limit": ocr_limits["monthly"],
        },
        "created_at": now().isoformat(),
    }
    reg.save_intake(store, ocr_guard.intake_record_to_disk_safe(intake))
    return intake


@router.post("/passes/intake/{intake_id}/confirm", response_model=Pass)
def confirm_intake(
    intake_id: str, store: Store, response: Response, body: IntakeConfirmIn | None = None
):
    try:
        pass_, created = reg.confirm_intake(store, intake_id, body)
    except reg.RegistrationError as e:
        return _fail(e)
    if created:
        intake = reg.get_intake(store, intake_id)
        ocr_guard.save_pass_clauses(store, pass_, intake)
        contract_diff.save_snapshot(store, pass_)
        warnings = list(intake.get("warnings") or [])
        _emit_registered(
            store,
            pass_,
            missing=_still_missing(pass_, list(intake.get("missing_fields") or [])),
            warning=warnings[0] if warnings else None,
        )
    response.status_code = 201 if created else 200
    return pass_


class ResolutionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: Route
    # 환불 입금은 금액 증빙이 필요해 /api/cases/{id}/refund-check 로만 기록한다
    kind: Literal["installment_stopped", "successor_accepted", "claim_filed"]
    note: str = Field(default="", max_length=200)


@router.post("/passes/{pass_id}/resolutions", response_model=Pass)
def add_resolution(pass_id: str, body: ResolutionIn, store: Store):
    """사용자가 확인한 경로별 진행·해결 기록 (S08). 해결된 경로는 같은 요청서를 다시 만들지 않는다.

    - installment_stopped: 카드사가 남은 할부 청구를 멈춤 (카드 경로만)
    - successor_accepted: 승계 업체에서 계속 이용하기로 함 (센터 경로만)
    - claim_filed: 신청함(진행 중, 해결 아님)
    같은 경로·종류는 한 번만 기록한다.
    """
    kind = ResolutionKind(body.kind)
    if kind is ResolutionKind.INSTALLMENT_STOPPED and body.route is not Route.CARD_COMPANY:
        return JSONResponse(
            {"error": "invalid_resolution", "detail": "할부 중지는 카드 경로만"}, 422
        )
    if kind is ResolutionKind.SUCCESSOR_ACCEPTED and body.route is not Route.BUSINESS:
        return JSONResponse(
            {"error": "invalid_resolution", "detail": "승계 수락은 센터 경로만"}, 422
        )
    with store.lock:
        p = store.get_pass(pass_id)
        if p is None:
            return JSONResponse({"error": "not_found", "detail": f"이용권 없음: {pass_id}"}, 404)
        if not any(r.kind is kind and r.route is body.route for r in p.resolutions):
            p.resolutions.append(
                Resolution(kind=kind, route=body.route, recorded_at=now(), note=body.note)
            )
            store.save_pass(p)
            store.record(RecordKind.DECIDED, f"[경로 기록] {body.route.value}: {kind.value}")
        return p


@router.get("/passes/{pass_id}", response_model=Pass)
def get_pass(pass_id: str, store: Store):
    try:
        return reg.get_pass(store, pass_id)
    except reg.RegistrationError as e:
        return _fail(e)


@router.patch("/passes/{pass_id}", response_model=Pass)
def update_pass(pass_id: str, body: PassPatch, store: Store):
    try:
        p = reg.update_pass(store, pass_id, body)
    except reg.RegistrationError as e:
        return _fail(e)
    contract_diff.save_snapshot(store, p)
    return p


@router.post("/passes/{pass_id}/usage", response_model=Pass)
def record_usage(pass_id: str, store: Store, body: UsageRecordIn | None = None):
    try:
        p = reg.record_usage(store, pass_id, body)
    except reg.RegistrationError as e:
        return _fail(e)
    on = (body and (body.on or body.last_used_on)) or now().date()
    prevention.log_usage(store, pass_id, p.usage.used_sessions, on, via="api")
    return p
