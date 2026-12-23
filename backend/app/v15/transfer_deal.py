"""H-3. 양도·양수 진행 기록: 조건 합의 → 입금·명의 변경·이용 확인 → 마무리.

- 내 세션 저장소에만 적는 기록이다. 돈을 보내거나 명의를 바꾸거나 상대방에게 연락하지 않는다
- 상대방의 동의는 사용자가 "상대방도 동의했다"고 적은 값이다. 떼돈이 확인한 사실이 아니다
- 입금 · 명의 변경 · 실제 이용 가능은 서로 다른 사실이라 따로 적고, 셋이 다 있어야 마무리한다
- 조건이 바뀌면 이전 동의를 무효로 하고, 등록 이용권의 남은 횟수·만료일이 바뀌어도 다시 묻는다
- 상태는 저장하지 않고 기록에서 계산한다 (CANCELLED · COMPLETED만 closed에 남긴다)
- 이용권 원본(Pass)은 바꾸지 않는다
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from app.approval.store import VersionConflict, new_id
from app.v15 import transfer_nearby as tn
from app.v15.common import as_date, now_kst

TRANSFER_DEAL = "transfer_deal"  # doc_id = deal_id

Role = Literal["seller", "buyer"]
Party = Literal["me", "other"]
CancelReason = Literal["center_refused", "terms_not_met", "no_contact", "changed_mind"]

STATUS_LABEL = {
    "NEGOTIATING": "조건 정하는 중",
    "AGREED": "조건을 정했어요",
    "IN_PROGRESS": "넘기는 중",
    "HANDOVER_PENDING": "마무리만 남았어요",
    "COMPLETED": "마쳤어요",
    "CANCELLED": "그만뒀어요",
}
TERM_KEYS = (
    "price",
    "fee",
    "fee_payer",
    "remaining_sessions",
    "expires_on",
    "handover_on",
    "center_consent",
)
NOTE = (
    "떼돈은 돈을 보내거나 명의를 바꾸지 않아요. 직접 확인한 내용을 적어 두는 기록이에요. "
    "상대방 동의도 내가 적은 내용이에요."
)


class DealError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


def _load(store, deal_id: str) -> tuple[int, dict[str, Any]]:
    hit = store.get_doc(TRANSFER_DEAL, deal_id)
    if hit is None:
        raise DealError(404, "deal_not_found", "양도 기록을 찾지 못했어요. 목록에서 골라 주세요.")
    return hit


def _pass_facts(store, pass_id: str | None) -> dict[str, Any] | None:
    """등록 이용권에서 지금 읽은 남은 횟수·만료일. 이용권이 없거나 지워졌으면 None."""
    p = store.get_pass(pass_id) if pass_id else None
    if p is None:
        return None
    total, used = p.contract.total_sessions, p.usage.used_sessions
    inst = p.payment.installment
    return {
        "remaining_sessions": total - used if total is not None and used is not None else None,
        "expires_on": p.contract.expires_on.isoformat() if p.contract.expires_on else None,
        "installments_left": inst.months - inst.paid_count if inst else 0,
        "title": f"{p.business.name} {p.business.branch or ''}".strip(),
    }


def _changed_since(store, deal: dict[str, Any]) -> list[str]:
    """합의한 조건과 지금 이용권이 다른 항목. 이용권에서 모르는 값은 비교하지 않는다."""
    facts = _pass_facts(store, deal.get("pass_id"))
    if facts is None:
        return []
    return [
        key
        for key in ("remaining_sessions", "expires_on")
        if facts[key] is not None and facts[key] != deal["terms"][key]
    ]


def _missing_terms(terms: dict[str, Any], today: date) -> list[dict[str, str]]:
    out = []
    if terms["price"] is None:
        out.append({"code": "price", "label": "거래 금액을 정해 주세요."})
    if terms["fee"] is None:
        out.append(
            {"code": "fee", "label": "양도 수수료를 센터에 물어보세요. 없다면 0원으로 적어요."}
        )
    elif terms["fee"] > 0 and terms["fee_payer"] is None:
        out.append({"code": "fee_payer", "label": "수수료를 누가 낼지 정해 주세요."})
    if terms["remaining_sessions"] == 0:
        out.append({"code": "no_sessions", "label": "남은 횟수가 없어 넘길 수 없어요."})
    expires = as_date(terms["expires_on"])
    if expires is None:
        out.append({"code": "expires_on", "label": "만료일을 확인해 주세요."})
    elif expires <= today:
        out.append({"code": "expired", "label": "만료일이 지났거나 오늘이라 넘길 수 없어요."})
    handover = as_date(terms["handover_on"])
    if handover is None:
        out.append({"code": "handover_on", "label": "명의를 바꿀 날을 정해 주세요."})
    elif expires and handover > expires:
        out.append({"code": "handover_late", "label": "명의를 바꿀 날이 만료일보다 늦어요."})
    if terms["center_consent"] is not True:
        out.append(
            {
                "code": "center_consent",
                "label": "센터가 명의 변경을 거절했어요. 다시 확인하기 전에는 돈을 보내지 마세요."
                if terms["center_consent"] is False
                else "센터가 명의 변경에 동의했는지 확인해 주세요.",
            }
        )
    return out


def _agreed(deal: dict[str, Any]) -> bool:
    current = deal["terms_version"]
    return deal["agreed"]["me"] == current and deal["agreed"]["other"] == current


def _status(deal: dict[str, Any]) -> str:
    if deal["closed"]:
        return deal["closed"]["status"]
    if not _agreed(deal):
        return "NEGOTIATING"
    checks, price = deal["checks"], deal["terms"]["price"]
    paid = checks["paid_amount"] >= price
    if paid and checks["registered_on"] and checks["usable_on"]:
        return "HANDOVER_PENDING"
    if checks["paid_amount"] or checks["registered_on"] or checks["usable_on"]:
        return "IN_PROGRESS"
    return "AGREED"


def _money(deal: dict[str, Any]) -> dict[str, Any]:
    """거래 대금과 수수료만 계산한다. 센터 환불금이나 남은 할부는 섞지 않는다."""
    terms = deal["terms"]
    price, fee, payer = terms["price"], terms["fee"], terms["fee_payer"]
    buyer_total = seller_net = None
    if price is not None and fee is not None and (fee == 0 or payer):
        buyer_total = price + (fee if payer == "buyer" else 0)
        seller_net = price - (fee if payer == "seller" else 0)
    paid = deal["checks"]["paid_amount"]
    return {
        "buyer_total": buyer_total,
        "seller_net": seller_net,
        "paid_amount": paid,
        "unpaid_amount": max(price - paid, 0) if price is not None else None,
        "price_per_session": round(price / terms["remaining_sessions"])
        if price is not None and terms["remaining_sessions"]
        else None,
    }


def _warnings(store, deal: dict[str, Any], status: str, changed: list[str]) -> list[str]:
    out = []
    checks, buyer = deal["checks"], deal["role"] == "buyer"
    if status == "CANCELLED":
        if checks["paid_amount"]:
            out.append(
                f"{'보낸' if buyer else '받은'} 돈 {checks['paid_amount']:,}원이 남아 있어요. "
                f"{'돌려받을' if buyer else '돌려줄'} 날짜를 문자로 정해 두세요."
            )
        if checks["registered_on"]:
            out.append("명의를 바꾼 기록이 있어요. 지금 누구 이름인지 센터에 확인해 주세요.")
        return out
    if status == "COMPLETED":
        return out
    if changed:
        out.append(
            "정한 조건과 지금 이용권이 달라요. 남은 횟수와 만료일을 고치고 다시 동의를 받아 주세요."
        )
    if checks["paid_amount"] and not checks["registered_on"]:
        out.append(
            "돈은 보냈는데 명의가 아직 그대로예요. 센터에 변경일을 확인해 주세요."
            if buyer
            else "돈은 받았는데 명의가 아직 내 이름이에요. 센터에 변경일을 확인해 주세요."
        )
    if checks["registered_on"] and _money(deal)["unpaid_amount"]:
        out.append(
            "명의는 바뀌었는데 거래 대금이 남아 있어요. 보낼 날짜를 정해 주세요."
            if buyer
            else "명의는 바뀌었는데 거래 대금이 남아 있어요. 내 계좌에서 입금액을 확인해 주세요."
        )
    facts = None if buyer else _pass_facts(store, deal.get("pass_id"))
    if facts and facts["installments_left"] > 0:
        out.append(
            f"남은 할부 {facts['installments_left']}회는 이용권을 넘겨도 내 카드로 청구돼요. "
            "받을 돈과 따로 챙겨 주세요."
        )
    return out


def view(store, deal_id: str) -> dict[str, Any]:
    version, deal = _load(store, deal_id)
    status, changed = _status(deal), _changed_since(store, deal)
    return {
        **deal,
        "version": version,
        "status": status,
        "status_label": STATUS_LABEL[status],
        "money": _money(deal),
        "missing_terms": _missing_terms(deal["terms"], now_kst().date())
        if status == "NEGOTIATING"
        else [],
        "changed_since_agreed": [] if deal["closed"] else changed,
        "warnings": _warnings(store, deal, status, changed),
        "note": NOTE,
        # 화면과 평가가 "실제로 실행했다"로 읽지 않게 한다
        "transaction_performed": False,
        "other_party_verified": False,
    }


def list_deals(store) -> list[dict[str, Any]]:
    rows = [view(store, deal_id) for deal_id, _v, _b in store.list_docs(TRANSFER_DEAL)]
    return sorted(rows, key=lambda r: (r["closed"] is None, r["created_at"]), reverse=True)


def _event(deal: dict[str, Any], kind: str, **data: Any) -> None:
    deal["events"] = [*deal["events"], {"kind": kind, "at": now_kst().isoformat(), **data}]


def start(
    store, *, pass_id: str | None = None, listing: tn.Listing | None = None
) -> dict[str, Any]:
    """등록 이용권(넘기는 쪽)이나 가상 양도글에서 기록을 시작한다. 같은 것은 하나만 진행한다."""
    if (pass_id is None) == (listing is None):
        raise DealError(422, "one_source", "이용권이나 양도글 중 하나만 골라 주세요.")
    if listing is not None and listing.side != "sell":
        # 구해요 글은 넘길 이용권이 있어야 하므로 내 이용권에서 시작한다
        raise DealError(422, "listing_is_buy", "넘길 이용권을 내 약속에서 먼저 골라 주세요.")
    facts = _pass_facts(store, pass_id)
    if pass_id is not None and facts is None:
        raise DealError(404, "pass_not_found", "내 약속에서 이용권을 다시 선택해 주세요.")
    terms: dict[str, Any] = dict.fromkeys(TERM_KEYS)
    if listing is not None:
        role, title = "buyer", f"{listing.business_name} {listing.branch or ''}".strip()
        terms.update(
            price=listing.asking_price,
            fee=listing.transfer_fee if listing.transfer_fee_known else None,
            remaining_sessions=listing.remaining_sessions,
            expires_on=listing.expires_on.isoformat() if listing.expires_on else None,
        )
    else:
        role, title = "seller", facts["title"]
        terms.update(remaining_sessions=facts["remaining_sessions"], expires_on=facts["expires_on"])
    source = {"pass_id": pass_id, "listing_id": listing.listing_id if listing else None}
    deal = {
        "deal_id": new_id("trd"),
        "role": role,
        "title": title,
        **source,
        "demo_listing": listing is not None,
        "terms": terms,
        "terms_version": 1,
        "agreed": {"me": None, "other": None},
        "checks": {"paid_amount": 0, "registered_on": None, "usable_on": None},
        "closed": None,
        "events": [],
        "created_at": now_kst().isoformat(),
    }
    _event(deal, "started")
    with store.lock:
        for deal_id, _v, body in store.list_docs(TRANSFER_DEAL):
            if any(body[k] != v for k, v in source.items()):
                continue
            if body["closed"] is None:
                raise DealError(
                    409, "active_deal_exists", "이미 진행 중인 기록이 있어요.", deal_id=deal_id
                )
            if body["closed"]["status"] == "COMPLETED":
                raise DealError(
                    409, "already_completed", "이미 마친 양도 기록이 있어요.", deal_id=deal_id
                )
        store.put_doc(TRANSFER_DEAL, deal["deal_id"], deal, expected_version=0)
        return view(store, deal["deal_id"])


def _change(store, deal_id: str, expected_version: int, apply) -> dict[str, Any]:
    """잠금 안에서 버전을 확인하고 한 번만 바꾼다. 연속 클릭의 두 번째 요청은 409가 된다."""
    with store.lock:
        version, deal = _load(store, deal_id)
        if version != expected_version:
            raise DealError(
                409, "version_conflict", "그사이 내용이 바뀌었어요. 다시 불러와 확인해 주세요."
            )
        if deal["closed"]:
            raise DealError(409, "deal_closed", "이미 끝난 기록이라 바꿀 수 없어요.")
        # 저장소가 돌려준 문서의 안쪽 값을 직접 고치지 않는다
        for key in ("terms", "agreed", "checks"):
            deal[key] = dict(deal[key])
        apply(deal)
        try:
            store.put_doc(TRANSFER_DEAL, deal_id, deal, expected_version=expected_version)
        except VersionConflict as e:
            raise DealError(
                409, "version_conflict", "그사이 내용이 바뀌었어요. 다시 불러와 확인해 주세요."
            ) from e
        return view(store, deal_id)


def set_terms(
    store, deal_id: str, *, expected_version: int, changes: dict[str, Any]
) -> dict[str, Any]:
    """조건을 고친다. 값이 실제로 바뀌면 조건 버전이 올라가고 양쪽 동의가 풀린다."""

    def apply(deal):
        terms = {**deal["terms"], **{k: changes[k] for k in TERM_KEYS if k in changes}}
        for key in ("expires_on", "handover_on"):
            if isinstance(terms[key], date):
                terms[key] = terms[key].isoformat()
        if terms["fee"] in (None, 0):
            terms["fee_payer"] = None
        if (
            terms["fee_payer"] == "seller"
            and terms["price"] is not None
            and terms["fee"] > terms["price"]
        ):
            raise DealError(422, "fee_over_price", "수수료가 거래 금액보다 커요. 확인해 주세요.")
        if (terms["price"] or 0) < deal["checks"]["paid_amount"]:
            raise DealError(
                422, "price_below_paid", "이미 적은 입금액보다 거래 금액이 작아요. 확인해 주세요."
            )
        if terms == deal["terms"]:
            return
        deal["terms"] = terms
        deal["terms_version"] += 1
        deal["agreed"] = {"me": None, "other": None}
        _event(deal, "terms_changed", terms_version=deal["terms_version"])

    return _change(store, deal_id, expected_version, apply)


def agree(
    store, deal_id: str, *, expected_version: int, party: Party, terms_version: int
) -> dict[str, Any]:
    def apply(deal):
        if terms_version != deal["terms_version"]:
            raise DealError(409, "stale_terms", "조건이 바뀌었어요. 새 조건을 확인해 주세요.")
        if _changed_since(store, deal):
            raise DealError(409, "pass_changed", "이용권 내용이 바뀌었어요. 조건을 고쳐 주세요.")
        missing = _missing_terms(deal["terms"], now_kst().date())
        if missing:
            raise DealError(422, "terms_incomplete", missing[0]["label"], missing=missing)
        deal["agreed"][party] = terms_version
        _event(deal, "agreed", party=party, terms_version=terms_version)

    return _change(store, deal_id, expected_version, apply)


def record_checks(
    store, deal_id: str, *, expected_version: int, changes: dict[str, Any]
) -> dict[str, Any]:
    """입금액(누적) · 명의 변경일 · 이용 확인일을 따로 적는다. 잘못 적으면 다시 고칠 수 있다."""

    def apply(deal):
        if not _agreed(deal):
            raise DealError(409, "not_agreed", "조건을 먼저 정하고 양쪽 동의를 적어 주세요.")
        checks, today = deal["checks"], now_kst().date()
        if "paid_amount" in changes:
            if changes["paid_amount"] > deal["terms"]["price"]:
                raise DealError(422, "overpaid", "거래 금액보다 큰 금액이에요. 확인해 주세요.")
            checks["paid_amount"] = changes["paid_amount"]
        for key in ("registered_on", "usable_on"):
            if key in changes:
                day = changes[key]
                if day is not None and day > today:
                    raise DealError(422, "future_date", "실제로 확인한 날짜를 적어 주세요.")
                checks[key] = day.isoformat() if day else None
        if checks["usable_on"] and not checks["registered_on"]:
            raise DealError(
                422, "register_first", "센터에서 명의를 바꾼 뒤에 이용할 수 있는지 확인해 주세요."
            )
        if checks["usable_on"] and checks["usable_on"] < checks["registered_on"]:
            raise DealError(422, "date_order", "이용 확인일이 명의 변경일보다 빨라요.")
        _event(deal, "checked", **checks)

    return _change(store, deal_id, expected_version, apply)


def complete(store, deal_id: str, *, expected_version: int) -> dict[str, Any]:
    def apply(deal):
        if _changed_since(store, deal):
            raise DealError(409, "pass_changed", "이용권 내용이 바뀌었어요. 조건을 고쳐 주세요.")
        if _status(deal) != "HANDOVER_PENDING":
            raise DealError(
                409,
                "handover_incomplete",
                "입금, 명의 변경, 이용 확인을 모두 적어야 마칠 수 있어요.",
            )
        deal["closed"] = {"status": "COMPLETED", "reason": None, "at": now_kst().isoformat()}
        _event(deal, "completed")

    return _change(store, deal_id, expected_version, apply)


def cancel(store, deal_id: str, *, expected_version: int, reason: CancelReason) -> dict[str, Any]:
    def apply(deal):
        deal["closed"] = {"status": "CANCELLED", "reason": reason, "at": now_kst().isoformat()}
        _event(deal, "cancelled", reason=reason)

    return _change(store, deal_id, expected_version, apply)
