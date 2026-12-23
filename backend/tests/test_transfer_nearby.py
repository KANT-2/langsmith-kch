"""H-2. 동네 양도·양수 (가상 양도글, 읽기 전용) — 정렬·필터·힌트·지역 검증·개인 위치 없음."""

from __future__ import annotations

import json

import pytest

from app.config import get_settings
from app.v15 import transfer_nearby as tn
from tests._v15_helpers import client_for
from tests.test_flow import user

AS_OF = "2026-12-22"
FORBIDDEN_KEYS = {"address", "road_address", "lat", "lng", "latitude", "longitude", "phone"}


@pytest.fixture
def ctx():
    passes = [
        user("pass-a"),  # biz-a-yeonnam → 마포구 연남동 · 필라테스
        user("pass-x", business__business_id="biz-unknown", business__name="Z필라테스"),
    ]
    with client_for(passes) as (c, store):
        yield c, store


def _get(client, **params):
    r = client.get("/api/transfer-listings", params={"as_of": AS_OF, **params})
    return r


def test_seed_is_marked_demo_and_has_only_gu_dong():
    raw = json.loads(tn.listings_path(get_settings()).read_text(encoding="utf-8"))
    assert raw["demo"] is True and "가상" in raw["_note"]
    rows = tn.load_listings(tn.listings_path(get_settings()))
    assert len(rows) >= 12
    assert all(r.dong in tn.REGIONS[r.gu] for r in rows)
    assert {r.side for r in rows} == {"sell", "buy"}
    for item in raw["listings"]:
        assert not FORBIDDEN_KEYS & set(item)


def test_sorted_same_dong_then_same_gu_then_other(ctx):
    client, _ = ctx
    r = _get(client, gu="마포구", dong="연남동")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["demo"] is True and out["read_only"] is True and "중개하지 않고" in out["note"]
    ranks = [x["distance_rank"] for x in out["items"]]
    assert ranks == sorted(ranks)
    labels = [x["distance_label"] for x in out["items"]]
    assert labels[0] == "같은 동네" and "같은 구" in labels and labels[-1] == "다른 구"
    assert all(x["dong"] == "연남동" for x in out["items"] if x["distance_label"] == "같은 동네")
    assert all(
        x["gu"] == "마포구" and x["dong"] != "연남동"
        for x in out["items"]
        if x["distance_label"] == "같은 구"
    )
    assert out["count"] == len(out["items"]) >= 12


def test_dong_only_fills_gu_and_no_area_gives_no_label(ctx):
    client, _ = ctx
    out = _get(client, dong="성수동").json()
    assert out["filters"]["gu"] == "성동구"
    assert out["items"][0]["dong"] == "성수동"
    none = _get(client).json()
    assert all(x["distance_label"] is None for x in none["items"])


def test_filters_category_and_side(ctx):
    client, _ = ctx
    out = _get(client, category="필라테스", side="sell").json()
    assert out["items"] and all(
        x["category"] == "필라테스" and x["side"] == "sell" and x["side_label"] == "넘겨요"
        for x in out["items"]
    )
    buys = _get(client, side="buy").json()["items"]
    assert buys and all(x["review_prefill"]["role"] == "seller" for x in buys)


def test_derived_hints_and_flags(ctx):
    client, _ = ctx
    items = {x["listing_id"]: x for x in _get(client).json()["items"]}
    one = items["tl-01"]  # 90만 원 / 18회, 원래 240만 원 / 40회, 수수료 5만 원
    assert one["price_per_session"] == 50000 and one["original_price_per_session"] == 60000
    assert one["days_left"] == 99 and one["flags"] == []
    two = {f["code"] for f in items["tl-02"]["flags"]}  # 1/10 만료, 수수료 모름, 7만 원 > 6만 원
    assert two == {"expiring_soon", "fee_unknown", "pricier_than_original"}
    assert items["tl-02"]["days_left"] == 19
    labels = {f["label"] for f in items["tl-02"]["flags"]}
    assert {"유효기간 30일 안 남음", "양도 수수료 확인 필요", "남은 횟수보다 비싸요"} == labels
    # 처음 가격을 모르면 비싸다고 말하지 않는다
    assert items["tl-08"]["original_price_per_session"] is None
    assert "pricier_than_original" not in {f["code"] for f in items["tl-08"]["flags"]}
    # 수수료 0원은 '확인됨'
    assert items["tl-04"]["transfer_fee"] == 0
    assert "fee_unknown" not in {f["code"] for f in items["tl-04"]["flags"]}


def test_expired_flag_on_later_date(ctx):
    client, _ = ctx
    r = client.get("/api/transfer-listings", params={"as_of": "2027-01-11"})
    tl02 = next(x for x in r.json()["items"] if x["listing_id"] == "tl-02")
    assert tl02["days_left"] == -1
    assert "expired" in {f["code"] for f in tl02["flags"]}


@pytest.mark.parametrize(
    "params",
    [
        {"side": "trade"},
        {"category": "볼링"},
        {"gu": "강남구"},
        {"dong": "역삼동"},
        {"gu": "성동구", "dong": "연남동"},
    ],
)
def test_bad_query_is_422(ctx, params):
    client, _ = ctx
    assert _get(client, **params).status_code == 422


def test_pass_id_defaults_area_and_category(ctx):
    client, _ = ctx
    out = _get(client, pass_id="pass-a").json()
    assert out["defaults_from_pass"] == {"gu": "마포구", "dong": "연남동", "category": "필라테스"}
    assert out["filters"]["category"] == "필라테스"
    assert out["items"][0]["distance_label"] == "같은 동네"
    # 직접 고른 구·동이 이용권 기본값보다 앞선다
    out2 = _get(client, pass_id="pass-a", dong="성수동").json()
    assert out2["filters"]["gu"] == "성동구"
    # 모르는 가게면 기본값 없이 그대로
    out3 = _get(client, pass_id="pass-x").json()
    assert out3["defaults_from_pass"] is None and out3["filters"]["category"] is None
    assert _get(client, pass_id="nope").status_code == 404


def test_no_exact_location_or_personal_field_in_response(ctx):
    client, _ = ctx
    out = _get(client, gu="마포구").json()

    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    assert not FORBIDDEN_KEYS & set(keys(out))
    assert "member_name" not in set(keys(out)) and "seller_name" not in set(keys(out))


def test_single_listing_and_prefill_runs_existing_review(ctx):
    client, store = ctx
    r = client.get("/api/transfer-listings/tl-01", params={"as_of": AS_OF})
    assert r.status_code == 200
    pre = r.json()["review_prefill"]
    assert pre["role"] == "buyer" and pre["remaining_sessions"] == 18
    assert client.get("/api/transfer-listings/none").status_code == 404
    before = len(store.passes)
    review = client.post(
        "/api/transfer-reviews",
        json={
            "role": pre["role"],
            "situation": "normal",
            "listing_only": pre["listing_only"],
            "save": False,
            "as_of": AS_OF,
            "payload": {
                "text": pre["text"],
                "remaining_sessions": pre["remaining_sessions"],
                "expires_on": pre["expires_on"],
                "biz_reg_no": pre["biz_reg_no"],
            },
        },
    )
    assert review.status_code == 201, review.text
    assert review.json()["remaining"]["remaining_sessions"] == 18
    assert len(store.passes) == before


def test_broken_seed_is_503(ctx, tmp_path, monkeypatch):
    client, _ = ctx
    bad = tmp_path / "listings.json"
    bad.write_text(
        json.dumps({"listings": [{"listing_id": "x", "address": "어딘가 1"}]}), encoding="utf-8"
    )
    monkeypatch.setattr(tn, "listings_path", lambda _s: bad)
    assert _get(client).status_code == 503


def test_every_demo_pass_has_an_area():
    """시연 이용권을 바꾸면 동네도 같이 넣어야 한다. 빠지면 화면이 동네를 못 고른다."""
    folder = tn._DEFAULT_LISTINGS.parents[1]
    ids = [
        d["business"]["business_id"]
        for d in (json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json"))
        if "business" in d
    ]
    assert len(ids) == 14
    for i in ids:
        gu, dong, category = tn.BUSINESS_AREA[i]
        assert dong in tn.REGIONS[gu]
        assert category is None or category in tn.CATEGORIES
