"""H-2. 동네 양도·양수 찾기 (읽기 전용, 가상 양도글).

- 시드: <FIXTURES_DIR>/listings/transfer_listings.json (없으면 data/demo/listings)
  (기본 data/demo/listings/transfer_listings.json). 모두 가상 데이터
- 위치는 구·동까지만 다룬다. 정확한 주소·좌표·연락처 필드는 스키마가 막는다 (extra="forbid")
- 정렬: 같은 동 → 같은 구 → 다른 구, 같은 거리 안에서는 최근 글 먼저
- 힌트(1회당 가격·만료까지 남은 날·주의 표시)는 코드로만 계산한다 (LLM 없음)
- 떼돈은 거래를 중개하지 않는다: 결제·연락·예약 기능 없음.
  조건 점검(/api/transfer-reviews)으로만 잇는다
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_DEFAULT_LISTINGS = (
    Path(__file__).resolve().parents[3] / "data" / "demo" / "listings" / "transfer_listings.json"
)


def listings_path(settings: Any) -> Path:
    """FIXTURES_DIR 폴더의 listings/를 먼저 보고, 없으면 data/demo/listings를 써요."""
    p = Path(getattr(settings, "fixtures_dir", "")) / "listings" / "transfer_listings.json"
    return p if p.is_file() else _DEFAULT_LISTINGS


Side = Literal["sell", "buy"]
CATEGORIES: tuple[str, ...] = (
    "필라테스",
    "요가",
    "헬스",
    "수영",
    "클라이밍",
    "골프",
    "바레",
    "어학",
)
Category = Literal["필라테스", "요가", "헬스", "수영", "클라이밍", "골프", "바레", "어학"]
assert set(CATEGORIES) == set(Category.__args__)  # 두 목록이 어긋나지 않게

# 데모 지역 (구 → 동). 화면의 구·동 선택지도 여기서 나간다
REGIONS: dict[str, tuple[str, ...]] = {
    "마포구": ("연남동", "합정동", "망원동", "서교동", "상암동"),
    "서대문구": ("신촌동", "연희동"),
    "성동구": ("성수동",),
}

# Pass 스키마는 모르는 필드를 막는다(extra="forbid") → 데모 가게의 구·동·업종은 여기 둔다.
# 업종이 None이면 양도글에 없는 업종(병원·미용 등)이라 동네만 고르고 종목은 거르지 않는다
BUSINESS_AREA: dict[str, tuple[str, str, str | None]] = {
    "biz-a-yeonnam": ("마포구", "연남동", "필라테스"),
    "biz-demo-yoga": ("마포구", "합정동", "요가"),
    "biz-demo-gym": ("마포구", "망원동", "헬스"),
    "biz-demo-swim": ("성동구", "성수동", "수영"),
    "biz-demo-academy": ("서대문구", "신촌동", "어학"),
    "biz-demo-climb": ("마포구", "서교동", "클라이밍"),
    "biz-demo-golf": ("마포구", "상암동", "골프"),
    "biz-demo-barre": ("서대문구", "연희동", "바레"),
    # 1년치 시연 이야기(민지)의 가상 가게
    "biz-minji-pilates": ("마포구", "연남동", "필라테스"),
    "biz-minji-pt": ("마포구", "망원동", "헬스"),
    "biz-minji-yoga": ("마포구", "합정동", "요가"),
    "biz-minji-english": ("서대문구", "신촌동", "어학"),
    "biz-minji-swim": ("성동구", "성수동", "수영"),
    "biz-minji-boxing": ("마포구", "서교동", None),
    "biz-minji-skin": ("마포구", "서교동", None),
    "biz-minji-ortho": ("마포구", "합정동", None),
    "biz-minji-dental": ("마포구", "연남동", None),
    "biz-minji-korean-med": ("마포구", "망원동", None),
    "biz-minji-hair": ("마포구", "연남동", None),
    "biz-minji-nail": ("마포구", "연남동", None),
    "biz-minji-study": ("서대문구", "신촌동", None),
    "biz-minji-pet": ("마포구", "상암동", None),
}

NOTE = "가상 양도글이에요. 떼돈은 거래를 중개하지 않고, 조건만 점검해요. 위치는 구·동까지만 써요."
EXPIRING_DAYS = 30


class NearbyError(Exception):
    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


class Listing(BaseModel):
    """가상 양도글 1건. 주소·좌표·연락처·실명 필드는 받지 않는다."""

    model_config = ConfigDict(extra="forbid")
    listing_id: str
    side: Side
    category: Category
    business_name: str
    branch: str | None = None
    gu: str
    dong: str
    remaining_sessions: int | None = Field(default=None, ge=0)
    expires_on: date | None = None
    asking_price: int | None = Field(default=None, ge=0)
    original_price: int | None = Field(default=None, ge=0)
    original_sessions: int | None = Field(default=None, gt=0)
    transfer_fee_known: bool = False
    transfer_fee: int | None = Field(default=None, ge=0)
    posted_on: date
    biz_reg_no: str | None = None  # 가상 사업자번호(가짜 명부용)만
    listing_text: str = ""


def load_listings(path: Path) -> list[Listing]:
    """시드 파일을 읽는다. 없거나 모양이 틀리면 503 (지어내지 않는다)."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = [Listing.model_validate(x) for x in raw.get("listings", [])]
    except (OSError, json.JSONDecodeError, ValidationError, AttributeError) as e:
        raise NearbyError(
            503, "listings_unavailable", "양도글을 불러오지 못했어요. 잠시 후 다시 시도해 주세요."
        ) from e
    for row in rows:
        if row.dong not in REGIONS.get(row.gu, ()):
            raise NearbyError(503, "listings_unavailable", "양도글 지역 정보가 맞지 않아요.")
    return rows


def area_of_pass(store, pass_id: str) -> tuple[str, str, str | None] | None:
    """등록 이용권의 가게 → (구, 동, 업종). 모르는 가게면 None."""
    p = store.get_pass(pass_id)
    if p is None:
        raise NearbyError(404, "pass_not_found", "내 약속에서 이용권을 다시 선택해 주세요.")
    return BUSINESS_AREA.get(p.business.business_id)


def resolve_area(gu: str | None, dong: str | None) -> tuple[str | None, str | None]:
    """구·동 검증. 동만 오면 구를 채운다. 모르는 구·동이면 422."""
    gu = (gu or "").strip() or None
    dong = (dong or "").strip() or None
    if gu is not None and gu not in REGIONS:
        raise NearbyError(422, "unknown_gu", "아직 이 구의 양도글은 없어요.")
    if dong is not None:
        owners = [g for g, ds in REGIONS.items() if dong in ds]
        if not owners:
            raise NearbyError(422, "unknown_dong", "아직 이 동네의 양도글은 없어요.")
        if gu is None:
            gu = owners[0]
        elif gu not in owners:
            raise NearbyError(422, "dong_not_in_gu", "구와 동을 다시 골라 주세요.")
    return gu, dong


def _per(price: int | None, sessions: int | None) -> int | None:
    if price is None or not sessions:
        return None
    return round(price / sessions)


def describe(row: Listing, *, gu: str | None, dong: str | None, as_of: date) -> dict[str, Any]:
    """양도글 1건 + 코드로 계산한 힌트."""
    if dong is not None and row.dong == dong and row.gu == gu:
        rank, label = 0, "같은 동네"
    elif gu is not None and row.gu == gu:
        rank, label = 1, "같은 구"
    elif gu is not None:
        rank, label = 2, "다른 구"
    else:
        rank, label = 2, None
    per = _per(row.asking_price, row.remaining_sessions)
    original_per = _per(row.original_price, row.original_sessions)
    days_left = (row.expires_on - as_of).days if row.expires_on else None
    flags: list[dict[str, str]] = []
    if days_left is not None and days_left < 0:
        flags.append({"code": "expired", "label": "유효기간이 지났어요"})
    elif days_left is not None and days_left <= EXPIRING_DAYS:
        flags.append({"code": "expiring_soon", "label": f"유효기간 {EXPIRING_DAYS}일 안 남음"})
    if not row.transfer_fee_known:
        flags.append({"code": "fee_unknown", "label": "양도 수수료 확인 필요"})
    if per is not None and original_per is not None and per > original_per:
        flags.append({"code": "pricier_than_original", "label": "남은 횟수보다 비싸요"})
    return {
        "listing_id": row.listing_id,
        "side": row.side,
        "side_label": "넘겨요" if row.side == "sell" else "구해요",
        "category": row.category,
        "business_name": row.business_name,
        "branch": row.branch,
        "gu": row.gu,
        "dong": row.dong,
        "distance_rank": rank,
        "distance_label": label,
        "remaining_sessions": row.remaining_sessions,
        "expires_on": row.expires_on.isoformat() if row.expires_on else None,
        "days_left": days_left,
        "asking_price": row.asking_price,
        "price_per_session": per,
        "original_price_per_session": original_per,
        "transfer_fee_known": row.transfer_fee_known,
        "transfer_fee": row.transfer_fee if row.transfer_fee_known else None,
        "posted_on": row.posted_on.isoformat(),
        "flags": flags,
        "demo": True,
        # /transfers 조건 점검에 그대로 넣을 값 (개인 정보 없음)
        "review_prefill": {
            # 넘겨요 글을 보는 사람은 넘겨받는 쪽, 구해요 글을 보는 사람은 넘기는 쪽
            "role": "buyer" if row.side == "sell" else "seller",
            "listing_only": True,
            "text": row.listing_text,
            "remaining_sessions": row.remaining_sessions,
            "expires_on": row.expires_on.isoformat() if row.expires_on else None,
            "biz_reg_no": row.biz_reg_no,
        },
    }


def search(
    listings: list[Listing],
    *,
    gu: str | None = None,
    dong: str | None = None,
    category: str | None = None,
    side: str | None = None,
    as_of: date,
) -> list[dict[str, Any]]:
    gu, dong = resolve_area(gu, dong)
    rows = [
        describe(r, gu=gu, dong=dong, as_of=as_of)
        for r in listings
        if (category is None or r.category == category) and (side is None or r.side == side)
    ]
    rows.sort(key=lambda x: x["listing_id"])
    rows.sort(key=lambda x: x["posted_on"], reverse=True)
    rows.sort(key=lambda x: x["distance_rank"])
    return rows


def regions_payload() -> list[dict[str, Any]]:
    return [{"gu": g, "dongs": list(ds)} for g, ds in REGIONS.items()]
