"""P0-02 놓친 권리·불리한 계약 조건 발견.

- 계약서 조항에서 환불·양도·휴회·연장·자동결제·해지 조건을 키워드 규칙으로 추출한다.
- 각 주제를 적용 기준일(as_of)에 시행 중인 법령·표준약관·분쟁해결기준과 나란히 비교한다.
- 사용자에게 불리할 수 있는 조건을 표시하되, 위법이라고 단정하지 않는다.
- 할부 항변권·분쟁 경로는 '가능성 검토'로만 안내한다 (권리 성립 단정 금지, 근거·불확실성·추가 확인).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.award import legal

TOPIC_LABEL = {
    "refund": "환불",
    "transfer": "양도·승계",
    "pause": "휴회·연기",
    "extension": "연장",
    "auto_payment": "자동결제",
    "cancellation": "해지·위약금",
}

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "refund": ("환불", "환급", "반환", "환수"),
    "transfer": ("양도", "승계", "양수"),
    "pause": ("휴회", "연기", "일시정지", "정지", "이용 중단"),
    "extension": ("연장", "재등록", "기간 추가"),
    "auto_payment": (
        "자동결제",
        "자동 결제",
        "자동갱신",
        "자동 갱신",
        "정기결제",
        "정기 결제",
        "자동이체",
    ),
    "cancellation": ("해지", "해제", "위약금", "중도"),
}

# 주제별 비교 기준 (source_id, article_id, 왜 이 조문을 함께 보는지)
TOPIC_BASIS: dict[str, list[tuple[str, str, str]]] = {
    "refund": [
        (
            "dispute_criteria_sports",
            "dispute_criteria_sports:art4-i2",
            "사업자 책임 있는 사유로 계약 해제 시 환급 기준(이용기간제)",
        ),
        (
            "dispute_criteria_sports",
            "dispute_criteria_sports:art2",
            "시설 이전·휴업·정원초과 등 정상 이용 곤란 시 환급 기준",
        ),
        ("yoga_pilates_terms", "yoga_pilates_terms:art9-p1", "요가·필라테스 표준약관 환급 기준표"),
        (
            "door_to_door_act",
            "door_to_door_act:art32-p1",
            "해지 시 손실을 현저히 초과하는 위약금 청구 금지",
        ),
    ],
    "transfer": [
        (
            "yoga_pilates_terms",
            "yoga_pilates_terms:art4-p6",
            "사업자 동의를 받아 회원자격을 제3자에게 양도할 수 있다는 표준약관",
        ),
        (
            "yoga_pilates_terms",
            "yoga_pilates_terms:art4-p5",
            "회원자격은 본인에 한정되고 공유·분할할 수 없다는 표준약관",
        ),
    ],
    "pause": [
        ("yoga_pilates_terms", "yoga_pilates_terms:art8-p1", "사업자와 협의하여 이용시기를 연기"),
        (
            "yoga_pilates_terms",
            "yoga_pilates_terms:art8-p3",
            "이용기간이 만료된 뒤에는 연기가 허용되지 않는다는 표준약관",
        ),
    ],
    "extension": [
        (
            "yoga_pilates_terms",
            "yoga_pilates_terms:art8-p1",
            "연기(일정 기간 미루기) 관련 조항 — 별도의 '연장' 조건은 계약서 원문 확인 필요",
        ),
    ],
    "auto_payment": [
        (
            "door_to_door_act",
            "door_to_door_act:art31",
            "계속거래는 계약기간 중 언제든지 해지할 수 있다는 규정 (자동결제 조건 확인 참고)",
        ),
        (
            "door_to_door_act",
            "door_to_door_act:art2-i10",
            "1개월 이상 정기 공급 계약(계속거래)의 정의",
        ),
    ],
    "cancellation": [
        (
            "dispute_criteria_sports",
            "dispute_criteria_sports:art5-i2",
            "소비자 책임 있는 사유로 계약을 해제할 때의 환급 기준",
        ),
        (
            "door_to_door_act",
            "door_to_door_act:art32-p1",
            "손실을 현저히 초과하는 위약금 청구 금지",
        ),
    ],
}

# 불리할 수 있는 조건 패턴. (id, 정규식, 주제, 이유, 함께 볼 기준)
UNFAVORABLE_PATTERNS: list[dict[str, Any]] = [
    {
        "id": "expiry_forfeit",
        "regex": re.compile(
            r"(만료|유효기간|기간이\s*지나|기간\s*경과)[^.]{0,40}"
            r"(소멸|환불[^.]{0,8}(불가|할\s*수\s*없|하지\s*않|안\s*됨)|사용[^.]{0,8}(못|할\s*수\s*없)|보강[^.]{0,6}불가)"
        ),
        "topic": "refund",
        "reason": "이용기간이 지나면 남은 횟수가 소멸하거나 환불·보강이 안 될 수 있는 조건이에요",
        "basis": [
            (
                "yoga_pilates_terms",
                "yoga_pilates_terms:art5-p2",
                "표준약관도 만료 시 잔여 수업 소멸을 규정",
            ),
            (
                "dispute_criteria_sports",
                "dispute_criteria_sports:art2",
                "정상 이용 곤란 시 환급 기준과 비교",
            ),
        ],
    },
    {
        "id": "no_refund",
        "regex": re.compile(r"환불[^.]{0,10}(불가|할\s*수\s*없|하지\s*않|되지\s*않|안\s*됨|금지)"),
        "topic": "refund",
        "reason": "환불을 제한하는 조건이에요",
        "basis": [
            (
                "dispute_criteria_sports",
                "dispute_criteria_sports:art4-i2",
                "사업자 책임 해제 시 환급 기준",
            ),
            ("yoga_pilates_terms", "yoga_pilates_terms:art9-p1", "표준약관 환급 기준표"),
        ],
    },
    {
        "id": "heavy_penalty",
        "regex": re.compile(
            r"위약금[^.]{0,20}(전액|100\s*%|전부|총\s*금액|이용료\s*전체|결제\s*금액)"
        ),
        "topic": "cancellation",
        "reason": "위약금이 결제 금액 전체나 전액에 해당하는 조건이에요",
        "basis": [
            ("door_to_door_act", "door_to_door_act:art32-p1", "손실을 현저히 초과하는 위약금 금지"),
            (
                "dispute_criteria_sports",
                "dispute_criteria_sports:art5-i2",
                "소비자 책임 해제 시 환급 기준",
            ),
        ],
    },
    {
        "id": "no_transfer",
        "regex": re.compile(
            r"(양도|양수|승계)[^.]{0,12}(불가|할\s*수\s*없|하지\s*않|금지|안\s*됨)"
        ),
        "topic": "transfer",
        "reason": "양도·승계를 제한하는 조건이에요",
        "basis": [
            ("yoga_pilates_terms", "yoga_pilates_terms:art4-p6", "사업자 동의 양도 가능(표준약관)"),
            ("yoga_pilates_terms", "yoga_pilates_terms:art4-p5", "본인 한정 이용(표준약관)"),
        ],
    },
    {
        "id": "no_pause",
        "regex": re.compile(r"(휴회|연기)[^.]{0,12}(불가|할\s*수\s*없|하지\s*않|금지|안\s*됨)"),
        "topic": "pause",
        "reason": "휴회·연기를 제한하는 조건이에요",
        "basis": [
            ("yoga_pilates_terms", "yoga_pilates_terms:art8-p1", "협의에 따른 이용 연기(표준약관)"),
        ],
    },
    {
        "id": "auto_pay_cancel_fee",
        "regex": re.compile(
            r"(자동결제|자동\s*갱신|정기결제|정기\s*결제)[^.]{0,24}"
            r"(해지|취소|중단)[^.]{0,16}(불가|할\s*수\s*없|수수료|위약금|별도\s*부과|안\s*됨)"
        ),
        "topic": "auto_payment",
        "reason": "자동결제 해지가 제한되거나 해지 수수료가 붙는 조건이에요",
        "basis": [
            ("door_to_door_act", "door_to_door_act:art31", "계속거래의 소비자 해지권"),
            ("door_to_door_act", "door_to_door_act:art32-p1", "과도한 위약금 금지"),
        ],
    },
    {
        "id": "extra_fee",
        "regex": re.compile(
            r"(추가|별도)[^.]{0,8}(수수료|비용|요금)[^.]{0,16}(부과|청구|내야|지불|납부)"
        ),
        "topic": "cancellation",
        "reason": "별도 수수료·비용을 부담하는 조건이에요",
        "basis": [
            ("door_to_door_act", "door_to_door_act:art32-p1", "손실을 현저히 초과하는 위약금 금지"),
        ],
    },
    {
        "id": "one_sided_change",
        "regex": re.compile(r"(일방|임의|사전\s*통보\s*없이)[^.]{0,10}(변경|해지|종료|정지|조정)"),
        "topic": "cancellation",
        "reason": "사업자가 일방적으로 조건을 바꿀 수 있는 조건이에요",
        "basis": [
            ("yoga_pilates_terms", "yoga_pilates_terms:art2-p2", "주요 내용 설명 의무(표준약관)"),
        ],
    },
    {
        "id": "right_waiver",
        "regex": re.compile(
            r"(이의|환불|소송|분쟁|재판)[^.]{0,14}(제기하지\s*않|포기|하지\s*않|하지\s*못)"
        ),
        "topic": "cancellation",
        "reason": "소비자의 이의 제기·분쟁 권리를 포기하게 하는 조건이에요",
        "basis": [
            (
                "dispute_criteria_sports",
                "dispute_criteria_sports:art5-i2",
                "소비자 책임 해제 시 환급 기준",
            ),
        ],
    },
]

INSTALLMENT_ARTICLES: list[tuple[str, str, str]] = [
    (
        "installment_act",
        "installment_act:art16-p1",
        "소비자는 일정 사유가 있으면 할부거래업자에게 할부금 지급을 거절할 수 있다",
    ),
    (
        "installment_act",
        "installment_act:art16-p2",
        "간접할부(신용카드 할부)는 대통령령 금액 이상이면 신용제공자에게도 지급 거절이 가능하다",
    ),
    ("installment_act", "installment_act:art16-p3", "거절할 수 있는 금액은 남아있는 할부금"),
    (
        "installment_act",
        "installment_act:art16-p7",
        "항변 중 분쟁이 해결될 때까지 불이익 조치 금지",
    ),
    (
        "installment_decree",
        "installment_decree:art11",
        "신용카드 할부는 할부가격 20만원 이상(시행령 제11조)",
    ),
    ("easylaw_card_installment", "easylaw_card_installment:art4", "할부항변권 안내"),
    ("easylaw_card_installment", "easylaw_card_installment:art5", "할부항변권 행사 사유 안내"),
]

_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def _clauses(store, p) -> list[dict[str, Any]]:
    from app.p0b import ocr_guard

    rows = ocr_guard.get_pass_clauses(store, p).get("clauses") or []
    out: list[dict[str, Any]] = []
    for c in rows:
        out.append(
            {
                "clause_id": str(c.get("clause_id") or ""),
                "title": str(c.get("title") or ""),
                "text": str(c.get("text") or ""),
                "page": c.get("page"),
                "page_known": bool(c.get("page_known")),
                "source": "ocr_clause" if c.get("page_known") else "contract_clause",
            }
        )
    return out


# v15 계약 분석(단일 규칙)의 카테고리 → #101 주제 매핑
_CATEGORY_TO_TOPIC = {
    "refund": "refund",
    "transfer": "transfer",
    "pause": "pause",
    "extension": "extension",
    "auto_payment": "auto_payment",
    "termination": "cancellation",
}


def _canonical_clauses(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """v15.contract_ops.analyze_clauses로 조항 분류·불리 표시를 판단한다 (단일 규칙)."""
    from app.v15 import contract_ops as cops

    return cops.analyze_clauses(clauses or [])


def extract_topics(clauses: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """v15 계약 조항 분류를 그대로 써서 #101 주제별 조항 목록을 만든다."""
    from app.v15 import contract_ops as cops

    analyzed = cops.analyze_clauses(clauses or [])
    grouped = cops.clauses_by_category(analyzed)
    raw_by_id = {str(c.get("clause_id")): c for c in (clauses or []) if isinstance(c, dict)}
    found: dict[str, list[dict[str, Any]]] = {t: [] for t in TOPIC_LABEL}
    for category, topic in _CATEGORY_TO_TOPIC.items():
        for a in grouped.get(category, []):
            raw = raw_by_id.get(str(a.get("clause_id")), {})
            text = str(raw.get("text") or a.get("text_excerpt") or "")
            found[topic].append(
                {
                    "clause_id": a.get("clause_id"),
                    "title": a.get("title") or "",
                    "quote": _norm(text)[:600],
                    "page": a.get("page"),
                    "page_known": bool(a.get("page_known")),
                }
            )
    return found


# v15 불리 표시(kind) → #101 패턴 id (둘 중복을 하나의 규칙으로 합침)
_FLAG_KIND_TO_PATTERN = {
    "expiry_forfeit": "expiry_forfeit",
    "refund_not_allowed": "no_refund",
    "penalty_full": "heavy_penalty",
    "penalty_above_reference": "heavy_penalty",
    "transfer_not_allowed": "no_transfer",
    "no_pause": "no_pause",
    "auto_payment_cancel_fee": "auto_pay_cancel_fee",
    "extra_fee": "extra_fee",
    "one_sided_change": "one_sided_change",
    "right_waiver": "right_waiver",
}
_PATTERN_BY_ID = {p["id"]: p for p in UNFAVORABLE_PATTERNS}


def _legal_refs(items: list[tuple[str, str, str]], as_of: date) -> dict[str, list[dict]]:
    refs = legal.refs_for(items, as_of)
    return {
        "in_force": [r for r in refs if r["in_force_at_as_of"]],
        "not_in_force": [r for r in refs if not r["in_force_at_as_of"]],
    }


def detect_unfavorable(clauses: list[dict[str, Any]], as_of: date) -> list[dict[str, Any]]:
    """v15 계약 분석의 불리 표시를 #101 응답 모양(근거·불확실성 포함)으로 변환한다."""
    analyzed = _canonical_clauses(clauses)
    raw_by_id = {str(c.get("clause_id")): c for c in (clauses or []) if isinstance(c, dict)}
    flags: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for a in analyzed:
        cid = str(a.get("clause_id") or "")
        raw = raw_by_id.get(cid, {})
        text = _norm(str(raw.get("text") or a.get("text_excerpt") or ""))
        title = str(a.get("title") or raw.get("title") or "")
        for f in a.get("flags") or []:
            pid = _FLAG_KIND_TO_PATTERN.get(f.get("kind"))
            if not pid:
                continue
            key = (cid or title, pid)
            if key in seen:
                continue
            seen.add(key)
            pat = _PATTERN_BY_ID[pid]
            m = pat["regex"].search(text)
            refs = _legal_refs(pat["basis"], as_of)
            flags.append(
                {
                    "flag_id": f"{key[0]}:{pid}",
                    "pattern_id": pid,
                    "topic": pat["topic"],
                    "clause_id": a.get("clause_id"),
                    "clause_title": title,
                    "quote": text[:600],
                    "matched_text": m.group(0) if m else None,
                    "reason": pat["reason"],
                    "level": "check",
                    "label": "불리할 수 있는 조건 — 확인 필요",
                    "basis": refs["in_force"],
                    "basis_not_in_force": refs["not_in_force"],
                    "uncertainty": (
                        "같은 내용이 표준약관에 있을 수도 있어 위법이라고 단정하지 않아요. "
                        "계약을 해제·환불하는 실제 사유와 시점에 따라 달라요."
                    ),
                }
            )
    return flags


def _installment_defense(p, as_of: date) -> dict[str, Any]:
    from app.v15 import contract_ops as cops

    refs = _legal_refs(INSTALLMENT_ARTICLES, as_of)
    inst = p.payment.installment
    method = str(p.payment.method.value)
    amount = p.payment.amount
    # 할부 항변 요건 판단은 v15.contract_ops.installment_defense_check 단일 규칙을 쓴다
    canonical = cops.installment_defense_check(
        method=method,
        price=amount,
        installment=inst.model_dump(mode="json") if inst is not None else None,
        grounds=None,
        as_of=as_of,
    )
    req_status = {r["id"]: r["status"] for r in canonical["requirements"]}
    if method != "card_installment" or inst is None or req_status.get("card_installment") != "met":
        return {
            "precheck": "not_card_installment",
            "claimable": False,
            "title": "할부 항변권 — 카드 할부 결제가 아니에요",
            "facts": {"payment_method": method},
            "basis": refs["in_force"],
            "basis_not_in_force": refs["not_in_force"],
            "uncertainty": ["카드 할부가 아니면 할부 항변권을 검토할 전제가 성립하지 않아요"],
            "needs_more_info": [],
            "assertion": "권리 성립을 단정하지 않아요 — 결제 방식부터 확인했어요.",
        }
    left = inst.months - inst.paid_count
    threshold_ok = req_status.get("min_amount") == "met"
    if req_status.get("remaining_installment") == "not_met" or left <= 0:
        return {
            "precheck": "no_remaining_installment",
            "claimable": False,
            "title": "할부 항변권 — 남은 할부 청구가 없어요",
            "facts": {
                "payment_method": method,
                "installment_months": inst.months,
                "paid_count": inst.paid_count,
                "remaining_count": 0,
                "installment_price": amount,
                "threshold_card_won": 200_000,
                "threshold_met": threshold_ok,
            },
            "basis": refs["in_force"],
            "basis_not_in_force": refs["not_in_force"],
            "uncertainty": [
                "이미 낸 할부금은 항변권 대상이 아니에요 — 카드사·분쟁 조정 경로를 확인해 주세요"
            ],
            "needs_more_info": [],
            "assertion": "권리 성립을 단정하지 않아요 — 남은 할부금이 없는 상태예요.",
        }
    needs: list[str] = [
        "서비스를 받지 못한 사실(폐업·운영 종료·중단)을 확인할 수 있는 공지·증빙이 필요해요"
    ]
    return {
        "precheck": "possible_if_service_not_provided" if threshold_ok else "below_threshold",
        "claimable": None,  # 단정하지 않음: 조건 충족 시 '검토 가능'일 뿐
        "title": (
            "할부 항변권 — 검토해 볼 수 있어요 (인정 여부는 카드사·분쟁 절차에서 결정)"
            if threshold_ok
            else "할부 항변권 — 할부가격이 기준 금액(20만 원) 미만이에요"
        ),
        "facts": {
            "payment_method": method,
            "installment_months": inst.months,
            "paid_count": inst.paid_count,
            "remaining_count": left,
            "installment_price": amount,
            "threshold_card_won": 200_000,
            "threshold_met": threshold_ok,
            "next_billing_on": inst.next_billing_on.isoformat() if inst.next_billing_on else None,
        },
        "basis": refs["in_force"],
        "basis_not_in_force": refs["not_in_force"],
        "uncertainty": [
            "할부 항변권은 서비스 미제공 등 사유가 확인되고"
            "카드사 심사를 거쳐야 인정 여부가 정해져요",
            "거절할 수 있는 범위는 아직 지급하지 않은 남은 할부금으로 한정돼요",
            "신용카드 할부(간접할부)는 할부가격 20만 원 이상일 때 신용제공자에게 주장할 수 있어요",
        ],
        "needs_more_info": needs,
        "assertion": "지금은 권리가 성립했다고 단정하지 않고, 근거 조문과 확인할 사실만 보여 줘요.",
    }


def analyze(store, pass_id: str, *, as_of: date | None = None) -> dict[str, Any]:
    """이용권 하나의 계약 조건 분석. 없는 이용권이면 KeyError."""
    p = store.get_pass(pass_id)
    if p is None:
        raise KeyError(pass_id)
    day = as_of or date.today()
    clauses = _clauses(store, p)
    topics = extract_topics(clauses)
    flags = detect_unfavorable(clauses, day)

    comparisons: list[dict[str, Any]] = []
    missing_topics: list[str] = []
    for topic, label in TOPIC_LABEL.items():
        refs = _legal_refs(TOPIC_BASIS[topic], day)
        rows = topics[topic]
        if rows:
            assessment = (
                f"계약서에서 '{label}' 관련 조항 {len(rows)}개를 찾았어요. "
                "아래 법령·표준약관과 나란히 보고, 다른 점이 있으면 확인이 필요해요."
            )
        else:
            missing_topics.append(topic)
            assessment = (
                f"계약서에서 '{label}' 조항을 찾지 못했어요. "
                "계약서에 없다고 권리가 없다는 뜻은 아니에요 — 약관·법령 기준을 함께 확인해 주세요."
            )
        comparisons.append(
            {
                "topic": topic,
                "label": label,
                "contract_found": bool(rows),
                "contract_clauses": rows,
                "basis": refs["in_force"],
                "basis_not_in_force": refs["not_in_force"],
                "assessment": assessment,
                "uncertainty": [
                    "이 화면은 근거 조문과 계약 조항을 나란히 보여 줄 뿐,"
                    " 권리 성립이나 위법 여부를 판단하지 않아요"
                ],
            }
        )

    from app.p0b import recovery

    dispute: dict[str, Any] = {"available": False, "routes": [], "note": ""}
    cases = [c for c in store.list_cases(p.pass_id)]
    if cases:
        try:
            out = recovery.dispute_routes(store, cases[0].case_id)
            dispute = {
                "available": not out.get("settled", False),
                "case_id": cases[0].case_id,
                "routes": [
                    {
                        "route": r.get("route"),
                        "title": r.get("title"),
                        "available": r.get("available"),
                        "unavailable_reason": r.get("unavailable_reason"),
                        "basis": r.get("basis"),
                    }
                    for r in out.get("routes", [])
                ],
                "note": out.get("note", ""),
            }
        except KeyError:
            pass
    else:
        dispute["note"] = "아직 이 이용권의 사건이 없어 분쟁 경로는 사건이 생기면 함께 안내해요"

    return {
        "pass_id": p.pass_id,
        "as_of": day.isoformat(),
        "business": {
            "name": p.business.name,
            "branch": p.business.branch,
            "product_name": p.contract.product_name,
        },
        "contract_version": p.contract.version,
        "clause_count": len(clauses),
        "topics": comparisons,
        "unfavorable_conditions": flags,
        "missing_topics": missing_topics,
        "installment_defense": _installment_defense(p, day),
        "dispute_paths": dispute,
        "legal_sources": legal.sources_status(day),
        "needs_more_info": [
            f"계약서에 '{TOPIC_LABEL[t]}' 조항을 찾지 못해"
            " 오프라인 약관·계약서 원문 확인이 필요해요"
            for t in missing_topics
        ],
        "disclaimer": (
            "이 분석은 계약서 조항과 기준일 현재 시행 중인 법령·표준약관을"
            " 나란히 보여 주는 참고 자료예요. "
            "권리 성립·위법 여부를 단정하지 않으며,"
            " 실제 판단은 분쟁기관·법원·전문가 상담이 필요해요."
        ),
    }
