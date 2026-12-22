"""H. 중고 이용권 양수 검토 (읽기 전용 안전 검토).

중고로 남의 이용권을 넘겨받기 전에 확인할 것을 정리한다. **아무것도 실행하지 않는다**:
양도·결제·송금·계약 변경 없음. 기존 OCR 조항 분석(contract_ops)·사업자 상태 조회(bizstatus)·
표준약관 기준일 연결을 재사용한다.

- 양도 가능 조건: 계약서의 양도 조항 + 표준약관 제4조 제6항(사업자 동의를 받아 양도)
- 잔여 횟수·만료일: OCR/입력 값 그대로 계산 (모르면 None)
- 양도 수수료: 계약서 문구에 있을 때만 찾는다 (없으면 '발견되지 않음', 0원으로 단정하지 않음)
- 사업자 상태: 기존 조회기(가짜 명부 또는 국세청). 폐업·휴업이면 경고
- 계약 승계 여부: 승계 조건 조항은 수집 자료에 없음 → 확인 필요로 둔다
- 추가 확인 사항 목록
- 시세 비교·가족 관리는 로드맵 (available=False 로 표시)
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.approval.store import new_id
from app.bizstatus import get_provider as default_status_provider
from app.bizstatus.lookup import BizStatus
from app.bizstatus.lookup import normalize as normalize_biz_no
from app.v15 import contract_ops as cops
from app.v15.common import as_date, biz_digits, law_ref, now_kst

TRANSFER_REVIEW = "transfer_review"  # doc_id = review_id

_STATUS_LABEL = {
    BizStatus.ACTIVE: "계속사업(정상 영업)",
    BizStatus.SUSPENDED: "휴업",
    BizStatus.CLOSED: "폐업",
    BizStatus.UNREGISTERED: "국세청에 없는 번호",
}
_FEE_WON = re.compile(r"수수료[^.\n]{0,20}?([0-9][0-9,]{2,})\s*원")
_FEE_PCT = re.compile(r"수수료[^.\n]{0,20}?(\d{1,3}(?:\.\d+)?)\s*%")


class TransferError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def _iso(dt: datetime | None = None) -> str:
    return (dt or now_kst()).isoformat()


def _fee_from_clauses(analyzed: list[dict[str, Any]]) -> dict[str, Any]:
    for c in analyzed:
        if "transfer" not in c["categories"]:
            continue
        text = c["text_excerpt"]
        pct = _FEE_PCT.search(text)
        won = _FEE_WON.search(text)
        if pct:
            return {
                "found": True,
                "clause_id": c["clause_id"],
                "type": "percent",
                "percent": float(pct.group(1)),
                "text": text,
            }
        if won:
            digits = re.sub(r"\D", "", won.group(1))
            return {
                "found": True,
                "clause_id": c["clause_id"],
                "type": "amount",
                "amount": int(digits),
                "text": text,
            }
        if "수수료" in text:
            return {
                "found": True,
                "clause_id": c["clause_id"],
                "type": "mentioned",
                "text": text,
                "note": "수수료가 있다고만 적혀 있고 금액·비율은 확인되지 않았어요",
            }
    return {
        "found": False,
        "note": "계약서 문구에서 양도 수수료를 찾지 못했어요 (없다는 뜻은 아니에요)",
    }


def review(
    store,
    *,
    pass_id: str | None = None,
    payload: dict[str, Any] | None = None,
    seller_name: str | None = None,
    seller_is_contract_member: bool | None = None,
    business_consent_confirmed: bool | None = None,
    status_provider: Any = None,
    as_of: date | datetime | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """양수 검토 1건. 저장소의 이용권을 읽거나 입력값을 받아 검토만 한다 (변경 없음)."""
    as_of_d = as_date(as_of) or now_kst().date()
    payload = dict(payload or {})
    warnings: list[str] = []

    if pass_id is not None:
        p = store.get_pass(pass_id)
        if p is None:
            raise TransferError(404, "pass_not_found", f"이용권 없음: {pass_id}")
        clauses = cops._pass_clauses(store, p)
        analyzed = cops.analyze_clauses(clauses)
        business_name = f"{p.business.name} {p.business.branch or ''}".strip()
        biz_no = biz_digits(p.business.biz_reg_no)
        total = p.contract.total_sessions
        used = p.usage.used_sessions
        expires_on = p.contract.expires_on
        price = p.contract.price
        member_name = p.member.display_name
        source = f"pass:{pass_id}"
    else:
        text = payload.get("text") or ""
        clauses = payload.get("clauses") or []
        if not clauses and text:
            clauses = [
                {"clause_id": f"c{i}", "title": "", "text": line}
                for i, line in enumerate(text.splitlines(), 1)
                if line.strip()
            ]
        analyzed = cops.analyze_clauses(clauses)
        business_name = payload.get("business_name")
        biz_no = biz_digits(payload.get("biz_reg_no"))
        total = payload.get("total_sessions")
        used = payload.get("used_sessions")
        expires_on = as_date(payload.get("expires_on"))
        price = payload.get("price")
        member_name = payload.get("member_name")
        pass_id = payload.get("pass_id")
        source = "listing_input"

    grouped = cops.clauses_by_category(analyzed)
    has_transfer = bool(grouped["transfer"])
    transfer_clause_texts = [
        {"clause_id": c["clause_id"], "text": c["text_excerpt"]} for c in grouped["transfer"]
    ]
    prohibited = any(
        flag["kind"] == "transfer_not_allowed" for c in grouped["transfer"] for flag in c["flags"]
    )

    # 양도 가능 조건
    terms_ref = law_ref("yoga_pilates_terms", ["yoga_pilates_terms:art4-p6"], as_of=as_of_d)
    if prohibited:
        transferability = {
            "status": "prohibited_by_clause",
            "label": "계약서에 양도 불가 문구가 있어요",
            "basis": transfer_clause_texts,
            "requires_business_consent": True,
            "note": (
                "표준약관은 사업자 동의를 받아 양도할 수 있다고 정하지만, "
                "계약서 문구가 더 불리할 수 있어 확인이 필요해요"
            ),
        }
    elif business_consent_confirmed is True:
        transferability = {
            "status": "allowed_with_consent",
            "label": "계약서 양도 조항·사업자 동의가 확인됐어요"
            if has_transfer
            else "사업자 동의가 확인됐어요 (계약서 양도 조항은 확인 필요)",
            "basis": transfer_clause_texts,
            "requires_business_consent": False,
        }
    elif has_transfer:
        transferability = {
            "status": "needs_business_consent",
            "label": "양도 조항은 있지만 사업자 동의가 필요해요",
            "basis": transfer_clause_texts,
            "requires_business_consent": True,
        }
    else:
        transferability = {
            "status": "needs_confirmation",
            "label": "계약서에 양도 조항이 없어 표준약관 기준(사업자 동의)으로 확인이 필요해요",
            "basis": terms_ref.get("articles", []),
            "requires_business_consent": True,
        }

    # 잔여 횟수·만료일 (모르면 None)
    remaining_sessions = total - used if isinstance(total, int) and isinstance(used, int) else None
    if remaining_sessions is not None and remaining_sessions < 0:
        remaining_sessions = 0
    days_left = (expires_on - as_of_d).days if expires_on else None
    remaining: dict[str, Any] = {
        "total_sessions": total,
        "used_sessions": used,
        "remaining_sessions": remaining_sessions,
        "expires_on": expires_on.isoformat() if expires_on else None,
        "days_left": days_left,
    }
    if (
        isinstance(price, int)
        and isinstance(total, int)
        and total > 0
        and remaining_sessions is not None
    ):
        remaining["remaining_value_estimate"] = price * remaining_sessions // total
        remaining["remaining_value_basis"] = (
            f"{price:,}원 ÷ {total}회 × 남은 {remaining_sessions}회 (단순 환산)"
        )

    # 양도 수수료
    fee = _fee_from_clauses(analyzed)

    # 사업자 상태
    biz_status: dict[str, Any]
    if not biz_no:
        biz_status = {
            "ok": False,
            "status": None,
            "source": None,
            "error": "missing_biz_reg_no",
            "label": "사업자등록번호를 몰라 조회하지 않았어요",
        }
        warnings.append("사업자등록번호가 없어 국세청 사업자 상태를 확인하지 못했어요")
    else:
        provider = status_provider or default_status_provider()
        try:
            lookup = provider.lookup(normalize_biz_no(biz_no))
            raw = lookup.model_dump(mode="json") if hasattr(lookup, "model_dump") else dict(lookup)
            status_val = raw.get("status")
            label = (
                _STATUS_LABEL.get(BizStatus(status_val), str(status_val)) if status_val else None
            )
            biz_status = {
                "ok": bool(raw.get("ok")),
                "status": status_val,
                "label": label,
                "source": raw.get("source"),
                "closed_on": raw.get("closed_on"),
                "error": raw.get("error"),
                "biz_reg_no": biz_no,
            }
            if biz_status["ok"] and status_val != BizStatus.ACTIVE.value:
                warnings.append(
                    f"사업자 상태가 '{label}'예요 — 양수 전에 사업자에게 직접 확인해 주세요"
                )
        except Exception as e:  # noqa: BLE001 — 조회 실패도 예외를 던지지 않고 기록
            biz_status = {
                "ok": False,
                "status": None,
                "source": None,
                "error": type(e).__name__,
                "label": "사업자 상태를 조회하지 못했어요",
            }

    # 계약 승계
    succession = {
        "status": "needs_confirmation",
        "label": "계약 승계 가능 여부는 확인이 필요해요",
        "basis_note": (
            "회원권 승계 조건 조항은 수집한 근거 자료에 없어요. "
            "계약서의 양도·승계 문구와 사업자 확인이 필요해요"
        ),
        "clause_basis": transfer_clause_texts,
    }
    if has_transfer and not prohibited and business_consent_confirmed is True:
        succession = {
            "status": "possible_with_consent",
            "label": "양도 조항과 사업자 동의가 확인돼 승계가 가능할 수 있어요",
            "basis_note": "최종 승계 여부는 사업자 확인이 필요해요",
            "clause_basis": transfer_clause_texts,
        }

    if seller_is_contract_member is False:
        warnings.append("양도인이 계약 명의자와 달라요 — 명의 도용·재양도 위험을 확인해 주세요")
    if seller_is_contract_member is None:
        warnings.append("양도인이 계약 명의자 본인인지 확인하지 않았어요")
    if days_left is not None and days_left < 0:
        warnings.append("이용권 유효기간이 이미 지났어요")
    if days_left is not None and 0 <= days_left <= 14:
        warnings.append(
            f"만료가 {days_left}일 남았어요 — 남은 기간에 다 쓸 수 있는지 확인해 주세요"
        )

    additional = [
        {
            "id": "business_consent",
            "required": True,
            "question": "사업자(업체)에 양도·명의 변경 동의를 받았나요?",
            "why": "표준약관상 회원자격 양도에는 사업자 동의가 필요해요",
        },
        {
            "id": "seller_identity",
            "required": True,
            "question": "양도인이 계약서의 회원 명의자 본인인가요? (신분증·계약서 대조)",
            "why": "명의가 다르면 나중에 권리를 주장하기 어려워요",
        },
        {
            "id": "transfer_fee",
            "required": bool(fee.get("found")),
            "question": "양도 수수료가 얼마인지 확인했나요?"
            if fee.get("found")
            else "계약서에 없는 양도 수수료를 따로 요구하지 않는지 확인했나요?",
            "why": "수수료가 있으면 실제로 내는 돈이 늘어나요",
        },
        {
            "id": "remaining_usage",
            "required": True,
            "question": "잔여 횟수·만료일을 업체에 직접 확인했나요?",
            "why": "양도인의 말만으로는 남은 횟수를 확정할 수 없어요",
        },
        {
            "id": "biz_status",
            "required": True,
            "question": "업체 사업자 상태가 정상 영업인가요?",
            "why": "폐업·휴업이면 양수한 이용권을 쓰지 못할 수 있어요",
        },
        {
            "id": "receipt_history",
            "required": False,
            "question": "기존 결제 내역·계약서 사본을 받았나요?",
            "why": "분쟁이 생겼을 때 원 계약 조건을 확인할 근거가 돼요",
        },
    ]

    out: dict[str, Any] = {
        "review_id": new_id("trv"),
        "flow": "read_only_review",
        "read_only": True,
        "actions_performed": [],
        "no_payment_note": "이 검토는 읽기만 해요. 양도·결제·송금·계약 변경은 하지 않아요",
        "as_of": as_of_d.isoformat(),
        "created_at": _iso(),
        "source": source,
        "pass_id": pass_id,
        "seller_name": seller_name,
        "seller_is_contract_member": seller_is_contract_member,
        "business_name": business_name,
        "biz_reg_no": biz_no,
        "member_name": member_name,
        "clauses": analyzed,
        "transferability": transferability,
        "remaining": remaining,
        "transfer_fee": fee,
        "business_status": biz_status,
        "contract_succession": succession,
        "additional_checks": additional,
        "warnings": warnings,
        "legal_basis": [terms_ref],
        "roadmap": {
            "market_price_comparison": {"available": False, "note": "시세 비교는 로드맵이에요"},
            "family_management": {
                "available": False,
                "note": "가족·지인 이용권 관리는 로드맵이에요",
            },
        },
        "transaction_performed": False,
    }
    if save:
        with store.lock:
            store.put_doc(TRANSFER_REVIEW, out["review_id"], out)
    return out


def list_reviews(store) -> list[dict[str, Any]]:
    rows = [body for _id, _v, body in store.list_docs(TRANSFER_REVIEW)]
    return sorted(rows, key=lambda r: r.get("created_at") or "", reverse=True)


def get_review(store, review_id: str) -> dict[str, Any]:
    hit = store.get_doc(TRANSFER_REVIEW, review_id)
    if hit is None:
        raise TransferError(404, "review_not_found", f"검토 기록 없음: {review_id}")
    return dict(hit[1])


__all__ = ["TRANSFER_REVIEW", "TransferError", "get_review", "list_reviews", "review"]
