"""수상 전략 핵심 흐름(P0-02~P0-07 · 조건부 18~20) API.

모든 경로는 /api/award/ 아래에 두어 기존 /api/passes/{id} 같은 경로와 충돌하지 않게 한다.
세션 저장소(Store) 안에서만 동작하고, 외부 발송·결제·금액 이동은 없다.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.api.deps import Store
from app.approval.store import KST, now
from app.award import (
    contract_terms,
    feedback,
    portfolio,
    replies,
    result_report,
    scope,
)
from app.award import deadlines as deadline_mod
from app.config import get_settings

router = APIRouter(prefix="/api/award", tags=["award"])


def _err(status: int, code: str, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"error": code, "detail": detail, **extra}, status_code=status)


# ------------------------------------------------------------------ P0-02


@router.get("/passes/{pass_id}/contract-review")
def pass_contract_review(pass_id: str, store: Store, as_of: date | None = None):
    """P0-02 놓친 권리·불리한 계약 조건 발견 (읽기 전용)."""
    try:
        return contract_terms.analyze(store, pass_id, as_of=as_of)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")


# ------------------------------------------------------------------ P0-03


@router.get("/passes/{pass_id}/deadlines")
def pass_deadlines(pass_id: str, store: Store, as_of: date | None = None):
    """P0-03 실행 가능한 마지막 날짜 (명시된 기한만, 나머지는 미확인)."""
    try:
        return deadline_mod.deadlines_for(store, pass_id, as_of=as_of)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")


@router.get("/passes/{pass_id}/deadline-impact")
def pass_deadline_impact(
    pass_id: str,
    store: Store,
    new_expires_on: date | None = None,
    as_of: date | None = None,
):
    """만료일을 바꿨을 때 목표·알림·요청서 영향 미리 보기 (저장 안 함)."""
    try:
        return deadline_mod.impact(store, pass_id, new_expires_on=new_expires_on, as_of=as_of)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")


# ------------------------------------------------------------------ P0-04


def _calendar_context(request: Request, store: Store, days: int):
    """(source, events, note). 실제 Google Calendar / 시험 대역 / 미연결을 구분한다."""
    from app.connectors import calendar as calendar_conn
    from app.connectors import tokens
    from app.connectors.google import WorkspaceError, make_workspace_provider

    settings = get_settings()
    ws = getattr(request.app.state, "workspace_provider", None) or make_workspace_provider(settings)
    try:
        key = tokens.connector_key(settings)
        bundle = tokens.load_token(store, "google", key)
    except Exception:  # noqa: BLE001 — 키가 없으면 연결 안 된 것으로 본다
        return "not_connected", None, None
    if bundle is None:
        return "not_connected", None, None
    if tokens.expires_soon(bundle):
        if not bundle.refresh_token:
            return "reauth_required", None, "Google 연결이 만료됐어요 — 다시 연결해 주세요"
        try:
            fresh = ws.refresh(bundle.refresh_token)
        except (WorkspaceError, NotImplementedError, Exception):  # noqa: BLE001
            return "reauth_required", None, "Google 연결을 갱신하지 못했어요 — 다시 연결해 주세요"
        fresh.connected_at = bundle.connected_at or fresh.connected_at
        tokens.save_token(store, "google", fresh, key)
        bundle = fresh
    try:
        out = calendar_conn.upcoming(
            store,
            ws,
            bundle.access_token,
            days=days,
            include_internal=False,
            now_dt=now(),
        )
    except Exception:  # noqa: BLE001 — 일정을 못 읽어도 나머지 최적화는 계속
        return "error", None, "캘린더 일정을 읽지 못했어요 — 일정 충돌은 확인하지 못했어요"
    provider_name = str(getattr(ws, "name", out.get("provider") or "unknown"))
    if provider_name == "google":
        return "google_calendar", out.get("events") or [], None
    return (
        "stub_not_real",
        out.get("events") or [],
        "시험용 Google 대역이 연결돼 있어요 — 실제 일정이 아니어서 충돌 판단에 쓰지 않았어요",
    )


@router.get("/pass-portfolio")
def pass_portfolio(
    request: Request,
    store: Store,
    as_of: date | None = None,
    days: int = Query(default=30, ge=1, le=90),
):
    """P0-04 여러 이용권 통합 최적화 (기존 우선순위·이용 속도 엔진 재사용)."""
    source, events, note = _calendar_context(request, store, days)
    return portfolio.optimize(
        store,
        as_of=as_of,
        calendar_source=source,
        calendar_events=events,
        calendar_note=note,
    )


# ------------------------------------------------------------------ P0-05


class GmailLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str = Field(min_length=1, max_length=240)
    case_id: str | None = None
    goal_id: str | None = None
    pass_id: str | None = None
    draft_id: str | None = None


class GmailReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: str = Field(min_length=1, max_length=300)
    thread_id: str = Field(min_length=1, max_length=240)
    body: str = Field(min_length=1, max_length=20000)
    sender: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=200)
    received_at: str | None = None
    # 사용자가 직접 받은 답장이라고 확인한 경우에만 명시한다 (v15 replies.assess_reply 규칙).
    source_trust: Literal["user_confirmed"] | None = None


@router.post("/gmail/links", status_code=201)
def create_gmail_link(body: GmailLinkIn, store: Store):
    try:
        link, created = replies.create_link(store, body.model_dump())
    except replies.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)
    return link if created else JSONResponse({**link, "duplicate": True}, status_code=200)


@router.get("/gmail/links")
def list_gmail_links(store: Store):
    items = replies.list_links(store)
    return {"links": items, "total": len(items)}


@router.get("/gmail/threads/{thread_id}")
def gmail_thread_status(thread_id: str, store: Store):
    try:
        return replies.thread_status(store, thread_id)
    except replies.ReplyError as e:
        return _err(e.status, e.code, e.detail)


@router.post("/gmail/replies", status_code=201)
def record_gmail_reply(body: GmailReplyIn, store: Store):
    try:
        reply, created = replies.record_reply(store, body.model_dump())
    except replies.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)
    return reply if created else JSONResponse({**reply, "duplicate": True}, status_code=200)


@router.get("/gmail/replies")
def list_gmail_replies(store: Store, link_id: str | None = None, thread_id: str | None = None):
    items = replies._replies(store, link_id=link_id, thread_id=thread_id)
    return {"replies": items, "total": len(items)}


@router.post("/gmail/replies/{reply_id}/prepare-request", status_code=201)
def prepare_follow_up_request(reply_id: str, store: Store):
    try:
        return replies.prepare_request(store, reply_id)
    except replies.ReplyError as e:
        return _err(e.status, e.code, e.detail, **e.extra)


# ------------------------------------------------------------------ P0-06


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_kind: str
    target_id: str | None = None
    action: str
    reason: str | None = None
    edited_fields: list[str] | dict | None = None
    recommendation_key: str | None = None
    pass_id: str | None = None
    case_id: str | None = None
    goal_id: str | None = None


class PersonalizationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


@router.post("/feedback", status_code=201)
def create_feedback(body: FeedbackIn, store: Store):
    try:
        return feedback.record(store, body.model_dump())
    except feedback.FeedbackError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/feedback")
def list_feedback(store: Store):
    items = feedback.list_feedback(store)
    return {
        "items": items,
        "total": len(items),
        "setting": feedback.setting(store),
        "note": "피드백은 추천 문구·순서에만 반영해요. 판단·금액·경로는 바꾸지 않아요.",
    }


@router.get("/personalization")
def personalization_summary(store: Store, pass_id: str | None = None):
    try:
        return feedback.summary(store, pass_id=pass_id)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")


@router.put("/personalization")
def set_personalization(body: PersonalizationIn, store: Store):
    try:
        return feedback.set_enabled(store, body.enabled)
    except feedback.FeedbackError as e:
        return _err(e.status, e.code, e.detail)


@router.get("/passes/{pass_id}/recommendations")
def pass_recommendations(pass_id: str, store: Store):
    """사실 기반 추천 후보 + 이전 거절·수정 피드백으로 억제된 항목."""
    try:
        rows = feedback.candidates(store, pass_id)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")
    return {
        "pass_id": pass_id,
        "items": rows,
        "shown": [r for r in rows if r["shown"]],
        "suppressed": [r for r in rows if r["suppressed"]],
        "facts_unchanged": True,
        "note": "억제는 추천 문구에만 적용돼요. 사건 판단·금액·경로는 그대로예요.",
    }


# ------------------------------------------------------------------ P0-07


@router.get("/result-report")
def result_report_endpoint(
    store: Store,
    month: str | None = None,
    format: str = "json",
):
    """P0-07 돈을 지킨 결과 리포트 (월간). format=pdf면 #95 생성기로 실제 PDF를 만든다."""
    try:
        if format == "pdf":
            data, doc = result_report.build_pdf(store, month=month)
            safe_month = doc["month"].replace("-", "")
            return Response(
                content=data,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="ttedon-result-report-{safe_month}.pdf"'
                    ),
                    "Content-Length": str(len(data)),
                    "Cache-Control": "no-store",
                },
            )
        if format not in ("json", ""):
            return _err(422, "invalid_format", "format은 json 또는 pdf 예요")
        return result_report.build(store, month=month)
    except result_report.ResultReportError as e:
        return _err(e.status, e.code, e.detail)
    except Exception as e:  # noqa: BLE001 — 폰트 없음·생성 실패를 빈 PDF로 대체하지 않는다
        from app.reports.pdf import PdfFontMissing

        if isinstance(e, PdfFontMissing):
            return _err(500, "pdf_font_missing", str(e))
        if format == "pdf":
            return _err(
                500,
                "pdf_generation_failed",
                "PDF를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요",
            )
        raise


# ------------------------------------------------------------------ 조건부 18~20


@router.get("/conditional-scope")
def conditional_scope():
    """18~20 조건부 검토 항목의 범위와 현재 상태 (코드·API 응답에 명시)."""
    return scope.scope_summary()


@router.get("/passes/{pass_id}/transfer-review")
def pass_transfer_review(pass_id: str, store: Store, as_of: date | None = None):
    """18번: 내 이용권 양도 가능성 읽기 전용 검토."""
    try:
        return scope.transfer_review(store, pass_id, as_of=as_of)
    except KeyError:
        return _err(404, "pass_not_found", f"이용권 없음: {pass_id}")


def now_kst_date() -> date:
    return now().astimezone(KST).date()
