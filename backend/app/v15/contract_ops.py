"""C. 계약 기반 예방 관리.

계약서 조항(이미 OCR 로 읽은 조항 원문)에서 환불·양도·휴회·연장·해지·자동결제 조항을 찾아
- 실제 행동 마감일을 계산한다. 계약서의 실제 날짜(만료일·다음 청구일)와 조항에 적힌 "N일 전"이
  모두 있을 때만 계산하고, 날짜가 없으면 지어내지 않고 `date=None` + 이유를 남긴다
- 불리 조항(환불 불가, 위약금 10% 초과, 양도 수수료, 해지 고지 기간 없는 자동결제, 면책)을 표시한다
- 적용 기준일(as_of)에 시행 중인 법령·표준약관·분쟁해결기준을 코퍼스에서 찾아 연결한다
  (시행일이 기준일 밖이면 in_force=False 로 쓰지 않는다)
- 할부 항변권 요건(카드 할부·할부가격 20만 원 이상·남은 할부금·법정 사유)을 확인한다.
  사유가 기록돼 있지 않으면 확정하지 않고 `needs_info` 로 둔다
- 조건(계약 버전·조항·이용량·만료일)이 바뀌면 위험·알림·계획을 다시 계산하고, 같은 까닭의
  알림은 알림 ID 로 중복을 막는다
- 계약 체결 전 검토(pre_contract)와 이미 등록한 이용권 관리(registered_pass)를 흐름으로 구분한다
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from typing import Any

from app.approval.store import new_id
from app.notifications.store import NotificationRecord, put_notification
from app.p0b import ocr_guard, prevention
from app.v15.common import (
    as_date,
    days_before,
    excerpt,
    law_ref,
    now_kst,
    pct_values,
)

REVIEW = "contract_review"  # 체결 전 검토 (doc_id = review_id)
PLAN_STATE = "prevention_state"  # doc_id = pass_id

CATEGORIES = ("refund", "transfer", "pause", "extension", "termination", "auto_payment")
CATEGORY_LABEL = {
    "refund": "환불",
    "transfer": "양도·승계",
    "pause": "휴회",
    "extension": "연장",
    "termination": "해지·위약금",
    "auto_payment": "자동결제",
}

_CAT_RE = {
    "refund": r"환불|환급",
    "transfer": r"양도|승계",
    "pause": r"휴회|일시\s*정지|이용\s*연기|연기",
    "extension": r"연장",
    "termination": r"해지|위약금|위약",
    "auto_payment": r"자동\s*결제|자동\s*청구|정기\s*결제|자동\s*갱신|자동\s*연장",
}

_PENALTY_CAP_PCT = (
    10.0  # 방문판매법 계속거래 위약금 고시(헬스·요가·필라테스 총 계약대금의 10%) 참고 수준
)
_INSTALLMENT_MIN_KRW = 200_000  # 할부거래법 시행령 제11조 (신용카드 20만 원)

# 카테고리 → 기준일 법령 연결 (source_id, [article_id])
_LEGAL_MAP: dict[str, list[tuple[str, list[str]]]] = {
    "refund": [
        ("yoga_pilates_terms", ["yoga_pilates_terms:art9-p1", "yoga_pilates_terms:art9-p2"]),
        (
            "dispute_criteria_sports",
            ["dispute_criteria_sports:art2", "dispute_criteria_sports:art4-i2"],
        ),
    ],
    "termination": [
        ("yoga_pilates_terms", ["yoga_pilates_terms:art9-p1"]),
        (
            "door_to_door_act",
            ["door_to_door_act:art31", "door_to_door_act:art32-p1", "door_to_door_act:art32-p3"],
        ),
    ],
    "pause": [
        ("yoga_pilates_terms", ["yoga_pilates_terms:art8-p1", "yoga_pilates_terms:art8-p3"]),
    ],
    "extension": [
        ("yoga_pilates_terms", ["yoga_pilates_terms:art8-p1", "yoga_pilates_terms:art11-p3"]),
    ],
    "transfer": [
        ("yoga_pilates_terms", ["yoga_pilates_terms:art4-p6"]),
    ],
    "auto_payment": [],  # 수집한 근거 자료에 자동결제 조항 없음 → 연결하지 않고 없다고 밝힘
}

_NO_SOURCE_NOTE = {
    "transfer": (
        "회원권 승계 조건 조항은 수집한 근거 자료에 없어요 "
        "(양도는 표준약관 제4조 제6항의 사업자 동의 조항만 연결)"
    ),
    "auto_payment": "자동결제·정기결제에 대한 근거 자료는 아직 수집하지 않았어요",
}

_INSTALLMENT_GROUNDS = {
    1: "할부계약이 불성립·무효인 경우",
    2: "할부계약이 취소·해제 또는 해지된 경우",
    3: "재화·용역이 공급 시기까지 공급되지 않은 경우",
    4: "할부거래업자가 하자담보책임을 이행하지 않은 경우",
    5: "그 밖의 채무불이행으로 할부계약의 목적을 달성할 수 없는 경우",
    6: "다른 법률에 따라 정당하게 청약을 철회한 경우",
}


class ContractError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def _iso(dt: datetime | None = None) -> str:
    return (dt or now_kst()).isoformat()


# ---------------------------------------------------------------- 조항 분류


def _clause_categories(title: str, text: str) -> list[str]:
    hay = f"{title} {text}"
    out = []
    for cat in CATEGORIES:
        if cat == "auto_payment":
            # '자동 연장'은 auto_payment로 본다
            if "자동" in hay and ("결제" in hay or "청구" in hay or "갱신" in hay or "연장" in hay):
                out.append(cat)
            continue
        if re.search(_CAT_RE[cat], hay):
            out.append(cat)
    return out


def _clause_flags(title: str, text: str, categories: list[str]) -> list[dict[str, Any]]:
    """불리 조항 표시. 문구·수치가 조항 원문에 있을 때만."""
    hay = f"{title} {text}"
    flags: list[dict[str, Any]] = []

    def add(kind: str, detail: str, severity: str = "warning") -> None:
        flags.append({"kind": kind, "detail": detail, "severity": severity})

    if "refund" in categories and re.search(
        r"환불\s*(?:은|는|이|가)?\s*불가|환불할\s*수\s*없|환불하지\s*않|환급하지\s*않", hay
    ):
        add(
            "refund_not_allowed",
            "환불할 수 없다는 문구가 있어요. 표준약관·분쟁해결기준과 달라 다툼의 여지가 있어요",
            "high",
        )
    if "termination" in categories or "위약" in hay:
        pcts = pct_values(hay)
        if pcts and max(pcts) > _PENALTY_CAP_PCT:
            add(
                "penalty_above_reference",
                (
                    f"위약금이 {max(pcts):g}%로 적혀 있어요. "
                    "계속거래 위약금 고시 참고 기준(계약대금의 10%)을 넘어요"
                ),
                "high",
            )
        if re.search(r"위약금[^.\n]{0,30}(?:전액|전부)|(?:전액|전부)[^.\n]{0,10}위약금", hay):
            add("penalty_full", "계약대금 전액을 위약금으로 본다는 문구가 있어요", "high")
    if "transfer" in categories and re.search(r"양도\s*(?:이\s*)?불가|양도할\s*수\s*없", hay):
        add("transfer_not_allowed", "양도할 수 없다는 문구가 있어요")
    if "transfer" in categories and re.search(r"수수료", hay):
        add("transfer_fee", "양도 수수료를 따로 낸다는 문구가 있어요")
    if "auto_payment" in categories and "해지" in hay and days_before(hay) is None:
        add(
            "auto_payment_no_notice_window",
            "자동결제 해지에 필요한 고지 기간(며칠 전)이 조항에 없어요",
        )
    if re.search(r"책임을\s*지지\s*(?:않|아니)|면책", hay):
        add("liability_excluded", "사업자 책임을 지지 않는다는 문구가 있어요")
    # #101 호환(P0-02) 패턴도 같은 기준으로 판단한다 (v15·award 단일 규칙)
    if re.search(
        r"(?:만료|유효기간|기간이\s*지나|기간\s*경과)[^.]{0,40}"
        r"(?:소멸|환불[^.]{0,8}(?:불가|할\s*수\s*없|하지\s*않|안\s*됨)|"
        r"사용[^.]{0,8}(?:못|할\s*수\s*없)|보강[^.]{0,6}불가)",
        hay,
    ):
        add(
            "expiry_forfeit",
            "이용기간이 지나면 남은 횟수가 소멸하거나 환불·보강이 안 될 수 있는 조건이에요",
        )
    if re.search(r"(?:휴회|연기)[^.]{0,12}(?:불가|할\s*수\s*없|하지\s*않|금지|안\s*됨)", hay):
        add("no_pause", "휴회·연기를 제한하는 조건이에요")
    if re.search(
        r"(?:자동결제|자동\s*갱신|정기결제|정기\s*결제)[^.]{0,24}"
        r"(?:해지|취소|중단)[^.]{0,16}(?:불가|할\s*수\s*없|수수료|위약금|별도\s*부과|안\s*됨)",
        hay,
    ):
        add("auto_payment_cancel_fee", "자동결제 해지가 제한되거나 해지 수수료가 붙는 조건이에요")
    if re.search(
        r"(?:추가|별도)[^.]{0,8}(?:수수료|비용|요금)[^.]{0,16}(?:부과|청구|내야|지불|납부)", hay
    ):
        add("extra_fee", "별도 수수료·비용을 부담하는 조건이에요")
    if re.search(r"(?:일방|임의|사전\s*통보\s*없이)[^.]{0,10}(?:변경|해지|종료|정지|조정)", hay):
        add("one_sided_change", "사업자가 일방적으로 조건을 바꿀 수 있는 조건이에요")
    if re.search(
        r"(?:이의|환불|소송|분쟁|재판)[^.]{0,14}(?:제기하지\s*않|포기|하지\s*않|하지\s*못)", hay
    ):
        add("right_waiver", "소비자의 이의 제기·분쟁 권리를 포기하게 하는 조건이에요")
    return flags


def analyze_clauses(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """조항 목록 → 카테고리·불리 표시가 붙은 목록. 원문(text)은 마스킹된 상태 그대로 둔다."""
    out = []
    for raw in clauses or []:
        if not isinstance(raw, dict):
            raw = (
                raw.model_dump()
                if hasattr(raw, "model_dump")
                else {
                    "clause_id": getattr(raw, "clause_id", None),
                    "title": getattr(raw, "title", ""),
                    "text": getattr(raw, "text", ""),
                }
            )
        c = raw
        title = str(c.get("title") or "")
        text = str(c.get("text") or "")
        cats = _clause_categories(title, text)
        flags = _clause_flags(title, text, cats)
        out.append(
            {
                "clause_id": c.get("clause_id"),
                "title": title,
                "page": c.get("page"),
                "page_known": bool(c.get("page_known", c.get("page") is not None)),
                "categories": cats,
                "category_labels": [CATEGORY_LABEL[x] for x in cats],
                "unfavorable": bool(flags),
                "flags": flags,
                "text_excerpt": excerpt(text, 220),
            }
        )
    return out


def clauses_by_category(analyzed: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {c: [] for c in CATEGORIES}
    for c in analyzed:
        for cat in c["categories"]:
            grouped[cat].append(c)
    return grouped


# ---------------------------------------------------------------- 행동 마감일


def _clause_ref_date(clause_text: str, pass_) -> tuple[date | None, str, str]:
    """조항 문구가 가리키는 기준 날짜와 그 이름. 날짜를 모르면 (None, ..., 이유)."""
    hay = clause_text
    inst = pass_.payment.installment if pass_ is not None else None
    if any(w in hay for w in ("청구", "결제일", "납부")):
        if inst is not None and inst.next_billing_on is not None:
            return inst.next_billing_on, "next_billing_on", "계약의 다음 청구일"
        return None, "next_billing_on", "다음 청구일이 계약에 없어요"
    if any(w in hay for w in ("만료", "종료일", "유효기간", "기간")):
        if pass_ is not None and pass_.contract.expires_on is not None:
            return pass_.contract.expires_on, "expires_on", "계약의 유효기간 만료일"
        return None, "expires_on", "계약서에 유효기간(만료일)이 없어요"
    if "개시" in hay or "시작" in hay:
        return None, "start_on", "계약서에 이용 시작일이 따로 없어 계산하지 않아요"
    return None, None, "조항이 가리키는 기준 날짜를 계약서에서 확인하지 못했어요"


def _clause_field(clause: Any, key: str) -> Any:
    if isinstance(clause, dict):
        return clause.get(key)
    return getattr(clause, key, None)


_EXPLICIT_FULL_DATE = re.compile(r"(20\d{2})\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})\s*일?")
_EXPLICIT_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*(?:까지|전까지|이내)")
_DAYS_BEFORE_ANY = re.compile(r"(\d+)\s*(일|주|개월)\s*전(?:까지|에|부터|에는)")
_DAYS_AFTER = re.compile(
    r"(?:만료일?|유효기간|이용기간|행사일?|계약일?)(?:부터|후|이후|기준)?\s*"
    r"(\d+)\s*(일|주|개월)\s*(?:이내|까지|후|이후|안에|내)"
)
_DAYS_AFTER_ALT = re.compile(
    r"(?:만료|유효기간|이용기간|행사)[^.]{0,8}(?:후|이후|지난\s*뒤)\s*"
    r"(\d+)\s*(일|주|개월)\s*(?:이내|까지|안에)"
)
_UNIT_DAYS = {"일": 1, "주": 7, "개월": 30}


def _shift_date(anchor: date, n: int, unit: str, *, before: bool) -> date:
    days = n * _UNIT_DAYS[unit]
    return anchor - timedelta(days=days) if before else anchor + timedelta(days=days)


def _explicit_clause_date(
    text: str, pass_, ref: date | None, ref_name: str, ref_detail: str
) -> tuple[date | None, str | None, str | None, str | None, str | None]:
    """조항 원문에서 실제 날짜를 읽는다.

    반환: (date, derivation, reason, reference, reference_date)
    - 절대 날짜(YYYY-MM-DD)·월일(1월 5일까지)·N일 전/후(만료일 기준)를 읽는다
    - 기준 날짜가 계약서에 없으면 날짜를 지어내지 않고 reason 을 남긴다
    """
    m = _EXPLICIT_FULL_DATE.search(text)
    if m:
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return day, f"조항에 적힌 날짜: {m.group(0)}", None, None, None
        except ValueError:
            pass
    m = _EXPLICIT_MONTH_DAY.search(text)
    if m:
        signed_on = pass_.contract.signed_on if pass_ is not None else None
        base_year = (ref or signed_on).year if (ref or signed_on) else None
        if base_year is not None:
            month, day_n = int(m.group(1)), int(m.group(2))
            try:
                day = date(base_year, month, day_n)
                if signed_on is not None and day < signed_on:
                    day = date(base_year + 1, month, day_n)
                return day, f"조항에 적힌 날짜: {month}월 {day_n}일까지", None, None, None
            except ValueError:
                pass
    m = _DAYS_BEFORE_ANY.search(text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        if ref is None:
            return None, None, ref_detail, ref_name, None
        day = _shift_date(ref, n, unit, before=True)
        return (
            day,
            f"{ref_detail}({ref.isoformat()})의 {n}{unit} 전",
            None,
            ref_name,
            ref.isoformat(),
        )
    m = _DAYS_AFTER.search(text) or _DAYS_AFTER_ALT.search(text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        if ref is None:
            return None, None, ref_detail, ref_name, None
        day = _shift_date(ref, n, unit, before=False)
        return (
            day,
            f"{ref_detail}({ref.isoformat()})의 {n}{unit} 후",
            None,
            ref_name,
            ref.isoformat(),
        )
    return None, None, None, None, None


def action_deadlines(pass_, analyzed: list[dict[str, Any]], as_of: date) -> list[dict[str, Any]]:
    """실제 날짜가 있을 때만 계산하는 행동 마감일 목록."""
    out: list[dict[str, Any]] = []
    # 1) 조항의 날짜(절대 날짜·월일·"N일 전/후") + 계약의 실제 날짜
    for c in analyzed:
        full_text = next(
            (
                str(_clause_field(cl, "text") or "")
                for cl in (pass_.contract.clauses if pass_ is not None else [])
                if _clause_field(cl, "clause_id") == c.get("clause_id")
            ),
            c["text_excerpt"],
        )
        ref, ref_name, ref_detail = _clause_ref_date(full_text, pass_)
        day, derivation, reason, used_ref, ref_date_iso = _explicit_clause_date(
            full_text, pass_, ref, ref_name, ref_detail
        )
        n = days_before(full_text)
        if day is None and reason is None and n is None:
            continue
        item: dict[str, Any] = {
            "kind": "clause_deadline",
            "categories": c["categories"],
            "label": (
                f"{c['title'] or '조항'} ({day.isoformat()} 까지)"
                if day is not None
                else f"{c['title'] or '조항'} ({n}일 전까지)"
            ),
            "clause_id": c.get("clause_id"),
            "basis_quote": c["text_excerpt"],
            "days_before": n,
            "reference_date": ref_date_iso or (ref.isoformat() if ref else None),
            "reference": used_ref or ref_name,
            "date": day.isoformat() if day else None,
            "computed": day is not None,
        }
        if day is None:
            item["reason"] = reason or ref_detail
        else:
            item["basis"] = derivation
            item["derivation"] = derivation
            item["days_left"] = (day - as_of).days
        out.append(item)

    # 2) 계약 자체의 실제 날짜 (조항과 무관하게 확인되는 날)
    if pass_ is not None:
        exp = pass_.contract.expires_on
        if exp is not None:
            out.append(
                {
                    "kind": "expires_on",
                    "categories": ["extension", "pause", "transfer"],
                    "label": "이용권 유효기간 만료",
                    "clause_id": None,
                    "basis_quote": None,
                    "reference_date": exp.isoformat(),
                    "reference": "expires_on",
                    "date": exp.isoformat(),
                    "computed": True,
                    "basis": "계약서의 유효기간 만료일",
                    "days_left": (exp - as_of).days,
                }
            )
        else:
            out.append(
                {
                    "kind": "expires_on",
                    "categories": ["extension"],
                    "label": "이용권 유효기간 만료",
                    "date": None,
                    "computed": False,
                    "reason": "계약서에 유효기간이 없어 마감일을 계산하지 않아요",
                }
            )
        inst = pass_.payment.installment
        if inst is not None and inst.next_billing_on is not None:
            out.append(
                {
                    "kind": "next_billing_on",
                    "categories": ["auto_payment", "termination"],
                    "label": "다음 할부 청구일",
                    "clause_id": None,
                    "reference_date": inst.next_billing_on.isoformat(),
                    "reference": "next_billing_on",
                    "date": inst.next_billing_on.isoformat(),
                    "computed": True,
                    "basis": "결제 정보의 다음 청구일",
                    "days_left": (inst.next_billing_on - as_of).days,
                }
            )
    out.sort(key=lambda d: (d.get("date") is None, d.get("date") or "", d.get("kind") or ""))
    return out


# ---------------------------------------------------------------- 법령 연결


def legal_basis(categories: list[str], *, as_of: date) -> dict[str, Any]:
    """계약서에 나온 조항 종류에 대한 법령 연결 (기준일 시행 판본만)."""
    links: list[dict[str, Any]] = []
    notes: list[str] = []
    seen: set[str] = set()
    for cat in categories:
        if cat in _NO_SOURCE_NOTE:
            notes.append(_NO_SOURCE_NOTE[cat])
        for sid, aids in _LEGAL_MAP.get(cat, []):
            if sid in seen:
                continue
            seen.add(sid)
            ref = law_ref(sid, aids, as_of=as_of)
            ref["for_category"] = cat
            links.append(ref)
    return {"as_of": as_of.isoformat(), "links": links, "notes": list(dict.fromkeys(notes))}


# ---------------------------------------------------------------- 할부 항변권 요건


def installment_defense_check(
    *,
    method: str | None,
    price: int | None,
    installment: dict[str, Any] | None,
    grounds: list[int] | None = None,
    as_of: date,
) -> dict[str, Any]:
    """할부 항변권(할부거래법 제16조·시행령 제11조) 요건 확인. 모르면 확정하지 않는다."""
    reqs: list[dict[str, Any]] = []
    inst = installment or {}

    def req(rid: str, label: str, status: str, detail: str, source_id: str) -> None:
        reqs.append(
            {"id": rid, "label": label, "status": status, "detail": detail, "source_id": source_id}
        )

    is_inst = method == "card_installment" and bool(inst)
    req(
        "card_installment",
        "신용카드 할부로 결제했나요?",
        "met" if is_inst else "not_met",
        "카드 할부 결제예요" if is_inst else "카드 할부 결제가 아니면 이 항변을 쓰기 어려워요",
        "installment_act:art16-p2",
    )
    if price is None:
        req(
            "min_amount",
            "할부가격이 20만 원 이상인가요?",
            "unknown",
            "결제 금액을 몰라 확인하지 못했어요",
            "installment_decree:art11",
        )
    else:
        ok = price >= _INSTALLMENT_MIN_KRW
        req(
            "min_amount",
            "할부가격이 20만 원 이상인가요?",
            "met" if ok else "not_met",
            f"할부가격 {price:,}원 (신용카드 기준 20만 원 이상)",
            "installment_decree:art11",
        )
    if is_inst:
        months = int(inst.get("months") or 0)
        paid = int(inst.get("paid_count") or 0)
        left = max(months - paid, 0)
        req(
            "remaining_installment",
            "지급하지 않은 남은 할부금이 있나요?",
            "met" if left > 0 else "not_met",
            f"남은 할부 {left}회 (전체 {months}회 중 {paid}회 납부)",
            "installment_act:art16-p3",
        )
    else:
        req(
            "remaining_installment",
            "지급하지 않은 남은 할부금이 있나요?",
            "unknown",
            "할부 정보가 없어 확인하지 못했어요",
            "installment_act:art16-p3",
        )
    if grounds:
        bad = [g for g in grounds if g not in _INSTALLMENT_GROUNDS]
        ok_g = bool(grounds) and not bad
        req(
            "statutory_ground",
            "법정 항변 사유(제16조 제1항 각 호)에 해당하나요?",
            "met" if ok_g else "not_met",
            "기록된 사유: "
            + ", ".join(
                f"{g}) {_INSTALLMENT_GROUNDS[g]}" for g in grounds if g in _INSTALLMENT_GROUNDS
            )
            if ok_g
            else "기록된 사유가 법정 사유에 맞지 않아요",
            "installment_act:art16-p1",
        )
    else:
        req(
            "statutory_ground",
            "법정 항변 사유(제16조 제1항 각 호)에 해당하나요?",
            "unknown",
            "해지·미공급·채무불이행 등 사유가 아직 확인되지 않았어요 (사유 없이 확정하지 않아요)",
            "installment_act:art16-p1",
        )

    if any(r["status"] == "not_met" for r in reqs):
        eligible = "not_eligible"
    elif all(r["status"] == "met" for r in reqs):
        eligible = "confirmed"
    else:
        eligible = "needs_info"

    amount_available: int | None = None
    if is_inst and price is not None:
        months = int(inst.get("months") or 0)
        paid = int(inst.get("paid_count") or 0)
        if months > 0:
            amount_available = price // months * max(months - paid, 0)

    refs = [
        law_ref(
            "installment_act",
            [
                "installment_act:art16-p1",
                "installment_act:art16-p2",
                "installment_act:art16-p3",
                "installment_act:art16-p4",
            ],
            as_of=as_of,
        ),
        law_ref("installment_decree", ["installment_decree:art11"], as_of=as_of),
        law_ref(
            "easylaw_card_installment",
            ["easylaw_card_installment:art4", "easylaw_card_installment:art5"],
            as_of=as_of,
        ),
    ]
    return {
        "eligible": eligible,
        "label": {
            "confirmed": "요건이 모두 확인돼요",
            "not_eligible": "요건에 맞지 않아요",
            "needs_info": "확인되지 않은 요건이 있어요",
        }[eligible],
        "requirements": reqs,
        "possible_amount": amount_available,
        "amount_note": "남은 할부금(단순 계산)이며 카드사 심사·약관에 따라 달라질 수 있어요"
        if amount_available is not None
        else None,
        "reason_codes": {str(k): v for k, v in _INSTALLMENT_GROUNDS.items()},
        "laws": refs,
        "as_of": as_of.isoformat(),
        "note": "할부 항변은 카드사가 인정 여부를 판단해요. 사유가 확인되지 않으면 확정하지 않아요",
    }


# ---------------------------------------------------------------- 계획 만들기


def _pass_clauses(store, pass_) -> list[dict[str, Any]]:
    saved = ocr_guard.get_pass_clauses(store, pass_)
    return saved.get("clauses") or []


def build_plan(store, pass_, *, as_of: date, grounds: list[int] | None = None) -> dict[str, Any]:
    """등록된 이용권의 예방 관리 계획 (읽기 전용 계산)."""
    saved = ocr_guard.get_pass_clauses(store, pass_)
    analyzed = analyze_clauses(saved.get("clauses") or [])
    grouped = clauses_by_category(analyzed)
    deadlines = action_deadlines(pass_, analyzed, as_of)
    cats = [c for c in CATEGORIES if grouped[c]]
    legal = legal_basis(cats, as_of=as_of)

    # 위험: 이용 속도 예측(실측 기록만)
    logs = prevention.usage_logs(store, pass_.pass_id)
    pace = prevention.predict_pace(pass_, logs, as_of)
    risks: list[dict[str, Any]] = []
    if pace.get("status") == "likely_unused":
        risks.append(
            {
                "kind": "expiry_unused",
                "severity": "high",
                "title": "만료일까지 남은 회차를 다 못 쓸 수 있어요",
                "detail": pace.get("message"),
                "projected_unused_sessions": pace.get("projected_unused_sessions"),
                "projected_unused_value": pace.get("projected_unused_value"),
                "basis": pace.get("basis"),
                "source": f"passes/{pass_.pass_id}/usage-pace",
            }
        )
    elif pace.get("status") == "likely_exhaust":
        risks.append(
            {
                "kind": "exhaust_soon",
                "severity": "info",
                "title": "이 속도면 회차가 먼저 떨어져요",
                "detail": pace.get("message"),
                "exhaust_on": pace.get("exhaust_on"),
                "basis": pace.get("basis"),
                "source": f"passes/{pass_.pass_id}/usage-pace",
            }
        )
    elif pace.get("status") == "expired":
        risks.append(
            {
                "kind": "expired",
                "severity": "high",
                "title": "이용권 유효기간이 지났어요",
                "detail": pace.get("message"),
            }
        )
    else:
        risks.append(
            {
                "kind": "no_estimate",
                "severity": "none",
                "title": "지금은 예측하지 않아요",
                "detail": pace.get("message") or "이용 기록이 충분하지 않아요",
                "reason": pace.get("reason"),
            }
        )

    # 가까운 마감일 (오늘 포함 지난 것·7일 내)
    upcoming = []
    for d in deadlines:
        if not d.get("computed") or not d.get("date"):
            continue
        days = (date.fromisoformat(d["date"]) - as_of).days
        if days <= 14:
            upcoming.append(
                {
                    "label": d["label"],
                    "date": d["date"],
                    "days_left": days,
                    "categories": d["categories"],
                    "kind": d["kind"],
                }
            )

    unfavorable = [c for c in analyzed if c["unfavorable"]]

    inst = pass_.payment.installment
    defense = installment_defense_check(
        method=str(getattr(pass_.payment.method, "value", pass_.payment.method)),
        price=pass_.contract.price if pass_.contract.price is not None else pass_.payment.amount,
        installment=inst.model_dump(mode="json") if inst is not None else None,
        grounds=grounds,
        as_of=as_of,
    )

    signature = _signature(pass_, analyzed, pace)
    return {
        "flow": "registered_pass",
        "pass_id": pass_.pass_id,
        "as_of": as_of.isoformat(),
        "signature": signature,
        "clauses": analyzed,
        "clauses_by_category": {k: [c["clause_id"] for c in v] for k, v in grouped.items()},
        "unfavorable_clauses": unfavorable,
        "deadlines": deadlines,
        "upcoming_deadlines": upcoming,
        "risks": risks,
        "legal_basis": legal,
        "installment_defense": defense,
        "pace": pace,
        "generated_at": _iso(),
    }


def _signature(pass_, analyzed: list[dict[str, Any]], pace: dict[str, Any]) -> str:
    payload = {
        "contract_version": pass_.contract.version,
        "price": pass_.contract.price,
        "total_sessions": pass_.contract.total_sessions,
        "expires_on": pass_.contract.expires_on.isoformat() if pass_.contract.expires_on else None,
        "used_sessions": pass_.usage.used_sessions,
        "next_billing_on": (
            pass_.payment.installment.next_billing_on.isoformat()
            if pass_.payment.installment and pass_.payment.installment.next_billing_on
            else None
        ),
        "clauses": [(c.get("clause_id"), c.get("unfavorable")) for c in analyzed],
        "pace_status": pace.get("status"),
        "exhaust_on": pace.get("exhaust_on"),
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:20]


def _diff_snapshots(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    out = []
    for key in (
        "contract_version",
        "price",
        "total_sessions",
        "expires_on",
        "used_sessions",
        "next_billing_on",
    ):
        if old.get(key) != new.get(key):
            out.append(key)
    return out


def _snapshot(pass_) -> dict[str, Any]:
    inst = pass_.payment.installment
    return {
        "contract_version": pass_.contract.version,
        "price": pass_.contract.price,
        "total_sessions": pass_.contract.total_sessions,
        "expires_on": pass_.contract.expires_on.isoformat() if pass_.contract.expires_on else None,
        "used_sessions": pass_.usage.used_sessions,
        "next_billing_on": inst.next_billing_on.isoformat()
        if inst and inst.next_billing_on
        else None,
    }


def recompute(
    store,
    pass_id: str,
    *,
    as_of: date | None = None,
    notify: bool = True,
    grounds: list[int] | None = None,
) -> dict[str, Any]:
    """조건 변경 감지 → 바뀐 경우에만 다시 계산하고 새 위험·임박 마감일을 알림(중복 금지)."""
    as_of = as_of or now_kst().date()
    p = store.get_pass(pass_id)
    if p is None:
        raise ContractError(404, "pass_not_found", f"이용권 없음: {pass_id}")
    with store.lock:
        plan = build_plan(store, p, as_of=as_of, grounds=grounds)
        snap = _snapshot(p)
        hit = store.get_doc(PLAN_STATE, pass_id)
        prev = dict(hit[1]) if hit else None
        changed = prev is None or prev.get("signature") != plan["signature"]
        changed_fields = _diff_snapshots(prev["snapshot"], snap) if prev else []
        notifications: list[dict[str, Any]] = []
        if changed and notify:
            notifications = _emit_prevention_notifications(store, p, plan, as_of)
        state = {
            "pass_id": pass_id,
            "signature": plan["signature"],
            "snapshot": snap,
            "checked_on": as_of.isoformat(),
            "updated_at": _iso(),
            "changed_fields": changed_fields,
            "notification_ids": sorted(
                {
                    *(prev or {}).get("notification_ids", []),
                    *[n["notification_id"] for n in notifications],
                }
            ),
            "changes": (
                (prev or {}).get("changes", [])
                + ([{"at": _iso(), "fields": changed_fields}] if changed and prev else [])
            )[-20:],
        }
        store.put_doc(PLAN_STATE, pass_id, state)
        plan["notifications"] = notifications
        plan["changed"] = changed
        plan["changed_fields"] = changed_fields
        return plan


def _emit_prevention_notifications(
    store, p, plan: dict[str, Any], as_of: date
) -> list[dict[str, Any]]:
    """같은 까닭의 알림은 notification_id 로 한 번만 (put_notification 이 중복을 막는다)."""
    out: list[dict[str, Any]] = []
    biz = f"{p.business.name} {p.business.branch or ''}".strip()
    for r in plan["risks"]:
        if r["severity"] not in ("high", "info"):
            continue
        if r["kind"] == "exhaust_soon" and not r.get("exhaust_on"):
            continue
        key = r["kind"] + ":" + str(r.get("exhaust_on") or p.contract.expires_on or "")
        nid = "ntf-prevention-" + hashlib.sha256(f"{p.pass_id}|{key}".encode()).hexdigest()[:16]
        rec = NotificationRecord(
            notification_id=nid,
            code="PASS_EXPIRY" if r["kind"] != "exhaust_soon" else "PASS_PACE",
            kind="action" if r["severity"] == "high" else "info",
            title=r["title"],
            body=f"{biz} · {r.get('detail') or ''}".strip(" ·"),
            target={"type": "pass", "pass_id": p.pass_id},
            created_at=now_kst(),
            meta={"reasons": [r["kind"]], "source": "prevention_plan"},
        )
        if put_notification(store, rec):
            out.append({"notification_id": nid, "code": rec.code, "title": rec.title})
    for d in plan["upcoming_deadlines"]:
        if d["days_left"] < 0 or d["kind"] == "expires_on":
            continue
        key = f"deadline:{d['kind']}:{d['label']}:{d['date']}"
        nid = "ntf-prevention-" + hashlib.sha256(f"{p.pass_id}|{key}".encode()).hexdigest()[:16]
        rec = NotificationRecord(
            notification_id=nid,
            code="PREPAY_DEADLINE",
            kind="action",
            title=f"{d['label']} 마감이 {d['days_left']}일 남았어요",
            body=f"{biz} · {d['date']} 까지 조항에 적힌 절차를 확인해 주세요",
            target={"type": "pass", "pass_id": p.pass_id, "deadline": d["date"]},
            created_at=now_kst(),
            meta={"reasons": ["clause_deadline"], "source": "prevention_plan"},
        )
        if put_notification(store, rec):
            out.append({"notification_id": nid, "code": rec.code, "title": rec.title})
    return out


# ---------------------------------------------------------------- 체결 전 검토


def review_before_signing(
    store,
    *,
    clauses: list[dict[str, Any]] | None = None,
    text: str | None = None,
    business_name: str | None = None,
    biz_reg_no: str | None = None,
    price: int | None = None,
    method: str | None = None,
    months: int | None = None,
    paid_count: int = 0,
    signed_on: date | None = None,
    expires_on: date | None = None,
    as_of: date | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """계약 체결 전 검토 흐름. 아직 등록되지 않은 계약서를 받아 조항·불리·법령·할부 요건만 본다."""
    as_of = as_of or now_kst().date()
    if clauses is None:
        clauses = ocr_guard.clauses_for_draft_from_text(text or "")
    analyzed = analyze_clauses(clauses)
    grouped = clauses_by_category(analyzed)
    cats = [c for c in CATEGORIES if grouped[c]]
    inst = (
        {"months": months, "paid_count": paid_count, "next_billing_on": None}
        if months is not None
        else None
    )
    defense = installment_defense_check(
        method=method, price=price, installment=inst, grounds=None, as_of=as_of
    )
    out = {
        "flow": "pre_contract",
        "flow_label": "계약 체결 전 검토",
        "as_of": as_of.isoformat(),
        "business_name": business_name,
        "biz_reg_no": biz_reg_no,
        "clauses": analyzed,
        "clauses_by_category": {k: [c["clause_id"] for c in v] for k, v in grouped.items()},
        "unfavorable_clauses": [c for c in analyzed if c["unfavorable"]],
        "legal_basis": legal_basis(cats, as_of=as_of),
        "installment_defense": defense,
        "deadlines": [],
        "note": "등록 전 계약서 검토예요. 실제 날짜가 없어 행동 마감일은 계산하지 않았어요",
        "requires_confirmation": True,
    }
    if signed_on:
        out["signed_on"] = signed_on.isoformat()
    if expires_on:
        out["deadlines"].append(
            {
                "kind": "expires_on",
                "label": "이용권 유효기간 만료",
                "date": expires_on.isoformat(),
                "computed": True,
                "days_left": (expires_on - as_of).days,
                "basis": "사용자가 입력한 만료일",
            }
        )
    if save:
        rid = new_id("review")
        with store.lock:
            store.put_doc(
                REVIEW,
                rid,
                {
                    "review_id": rid,
                    "as_of": as_of.isoformat(),
                    "business_name": business_name,
                    "biz_reg_no": biz_reg_no,
                    "result": out,
                    "created_at": _iso(),
                },
            )
        out["review_id"] = rid
    return out


def get_plan(
    store, pass_id: str, *, as_of: date | None = None, grounds: list[int] | None = None
) -> dict[str, Any]:
    as_of = as_of or now_kst().date()
    p = store.get_pass(pass_id)
    if p is None:
        raise ContractError(404, "pass_not_found", f"이용권 없음: {pass_id}")
    plan = build_plan(store, p, as_of=as_of, grounds=grounds)
    hit = store.get_doc(PLAN_STATE, pass_id)
    plan["state"] = dict(hit[1]) if hit else None
    return plan


def signed_on_from(value: str | None) -> date | None:
    return as_date(value)


__all__ = [
    "CATEGORIES",
    "PLAN_STATE",
    "REVIEW",
    "ContractError",
    "action_deadlines",
    "analyze_clauses",
    "build_plan",
    "clauses_by_category",
    "get_plan",
    "installment_defense_check",
    "legal_basis",
    "recompute",
    "review_before_signing",
]
