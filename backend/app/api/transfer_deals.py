"""H-3. 양도·양수 진행 기록 API. 내 세션 안의 기록만 다루고 송금·명의 변경·발송은 없다."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings
from app.v15 import transfer_deal as td
from app.v15 import transfer_nearby as tn

from .deps import Store

router = APIRouter(prefix="/api/transfer-deals", tags=["transfer-deals"])

Won = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartIn(_In):
    pass_id: str | None = None
    listing_id: str | None = None


class _Versioned(_In):
    expected_version: int


class TermsIn(_Versioned):
    """보낸 항목만 바꾼다. null은 '아직 몰라요'."""

    price: Won | None = None
    fee: Won | None = None
    fee_payer: td.Role | None = None
    remaining_sessions: Annotated[int, Field(strict=True, ge=0, le=100_000)] | None = None
    expires_on: date | None = None
    handover_on: date | None = None
    center_consent: bool | None = None


class AgreeIn(_Versioned):
    party: Literal["me", "other"]
    terms_version: int


class ChecksIn(_Versioned):
    paid_amount: Won = 0
    registered_on: date | None = None
    usable_on: date | None = None


class CancelIn(_Versioned):
    reason: td.CancelReason


def _run(job) -> Any:
    try:
        return job()
    except (td.DealError, tn.NearbyError) as e:
        extra = getattr(e, "extra", {})
        return JSONResponse({"error": e.code, "detail": e.detail, **extra}, status_code=e.status)


def _changes(body: _Versioned) -> dict[str, Any]:
    return {k: getattr(body, k) for k in body.model_fields_set if k != "expected_version"}


def _listing(listing_id: str | None) -> tn.Listing | None:
    if listing_id is None:
        return None
    for row in tn.load_listings(tn.listings_path(get_settings())):
        if row.listing_id == listing_id:
            return row
    raise td.DealError(
        404, "listing_not_found", "양도글을 찾지 못했어요. 목록에서 다시 골라 주세요."
    )


@router.post("", status_code=201)
def start_deal(body: StartIn, store: Store):
    return _run(lambda: td.start(store, pass_id=body.pass_id, listing=_listing(body.listing_id)))


@router.get("")
def list_deals(store: Store):
    rows = td.list_deals(store)
    return {"items": rows, "count": len(rows)}


@router.get("/{deal_id}")
def get_deal(deal_id: str, store: Store):
    return _run(lambda: td.view(store, deal_id))


@router.patch("/{deal_id}/terms")
def update_terms(deal_id: str, body: TermsIn, store: Store):
    return _run(
        lambda: td.set_terms(
            store, deal_id, expected_version=body.expected_version, changes=_changes(body)
        )
    )


@router.post("/{deal_id}/agree")
def agree(deal_id: str, body: AgreeIn, store: Store):
    return _run(
        lambda: td.agree(
            store,
            deal_id,
            expected_version=body.expected_version,
            party=body.party,
            terms_version=body.terms_version,
        )
    )


@router.patch("/{deal_id}/checks")
def update_checks(deal_id: str, body: ChecksIn, store: Store):
    return _run(
        lambda: td.record_checks(
            store, deal_id, expected_version=body.expected_version, changes=_changes(body)
        )
    )


@router.post("/{deal_id}/complete")
def complete(deal_id: str, body: _Versioned, store: Store):
    return _run(lambda: td.complete(store, deal_id, expected_version=body.expected_version))


@router.post("/{deal_id}/cancel")
def cancel(deal_id: str, body: CancelIn, store: Store):
    return _run(
        lambda: td.cancel(
            store, deal_id, expected_version=body.expected_version, reason=body.reason
        )
    )
