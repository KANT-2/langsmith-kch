"""경로별 회수 비교(03-02) · 시간 비용 정책(03-06) · 분쟁 경로 상세(05-06).

- 금액은 기존 verify.money.summarize 가 계산한 두 값(미이용 회차 환산·남은 할부 원금)만 쓴다.
  서로 다른 경로의 금액은 절대 합산하지 않는다 (sum_allowed=False).
- 모르는 값은 0으로 채우지 않는다: amount=None, known=False, reason=...
- 시간 비용은 가정(시간당 가치·예상 소요)을 명시한 제안일 뿐, 사용자의 결정을 대신하지 않는다.
"""

from __future__ import annotations

from typing import Any

from app.events.refund_check import installment_dispute
from app.schemas import GuaranteeStatus, PaymentMethod, Route
from app.verify.money import summarize

ROUTE_LABEL = {
    Route.CARD_COMPANY: "카드사",
    Route.BUSINESS: "센터(사업자)",
    Route.CONSUMER_AGENCY: "한국소비자원 1372",
    Route.SUCCESSOR: "승계 업체",
    Route.GUARANTOR: "보증기관",
}

# ---- 03-06 시간 비용 정책 표 -------------------------------------------------
DEFAULT_HOURLY_VALUE_KRW = 20_000
SILENT_AMOUNT_THRESHOLD_KRW = 10_000
EFFORT_MINUTES = {
    Route.CARD_COMPANY: 20,
    Route.BUSINESS: 30,
    Route.CONSUMER_AGENCY: 90,
    Route.SUCCESSOR: 15,
    Route.GUARANTOR: 60,
}


def time_cost_policy() -> dict[str, Any]:
    return {
        "unit": "원",
        "assumptions": {
            "hourly_value_krw": DEFAULT_HOURLY_VALUE_KRW,
            "note": "사용자의 실제 시간 가치는 알 수 없어 시간당 20,000원으로 가정한 제안이에요",
        },
        "silent_threshold_krw": SILENT_AMOUNT_THRESHOLD_KRW,
        "effort_minutes": {r.value: m for r, m in EFFORT_MINUTES.items()},
        "rule": [
            "확인된 회수액이 10,000원 이하면 알림 없이 조용히 안내만 제안(SILENT)",
            "회수액 - 예상 시간 비용이 0 이하면 알림 없이 조용히 안내만 제안",
            "금액을 하나도 모르면 제안하지 않음(unknown)",
            "제안은 사용자 결정을 대신하지 않아요 — 원하면 그대로 진행해요",
        ],
        "user_choice_remains": True,
    }


def _effort_cost(route: Route, hourly: int) -> int:
    return round(EFFORT_MINUTES[route] / 60 * hourly)


def _route_amount(p, route: Route, money) -> dict[str, Any]:
    """경로 하나의 (금액 또는 미확인 사유). 금액은 다른 경로와 합치지 않는다."""
    if route is Route.CARD_COMPANY:
        if p.payment.method is not PaymentMethod.CARD_INSTALLMENT:
            return {
                "amount": None,
                "known": False,
                "value_kind": "money",
                "reason": "카드 할부 결제가 아니라 남은 할부 원금이 없어요",
                "basis": f"결제 방식: {p.payment.method.value}",
            }
        if money.remaining_installment_principal is None:
            return {
                "amount": None,
                "known": False,
                "value_kind": "money",
                "reason": "결제 금액·할부 개월을 확인하지 못해 계산하지 않았어요",
                "basis": money.basis,
            }
        return {
            "amount": money.remaining_installment_principal,
            "known": True,
            "value_kind": "money",
            "reason": None,
            "basis": "남은 할부 원금(수수료 제외) · " + money.basis,
        }
    if route is Route.BUSINESS:
        if money.unused_value is None:
            return {
                "amount": None,
                "known": False,
                "value_kind": "money",
                "reason": "가격·총 회차·사용 횟수를 확인하지 못해 계산하지 않았어요",
                "basis": money.basis,
            }
        return {
            "amount": money.unused_value,
            "known": True,
            "value_kind": "money",
            "reason": None,
            "basis": "미이용 회차 단순 환산(계약서 환급식 확인 전) · " + money.basis,
        }
    if route is Route.GUARANTOR:
        if p.contract.prepayment_guarantee is GuaranteeStatus.VERIFIED:
            if money.unused_value is None:
                return {
                    "amount": None,
                    "known": False,
                    "value_kind": "money",
                    "reason": "가격·회차를 확인하지 못해 계산하지 않았어요",
                    "basis": money.basis,
                }
            return {
                "amount": money.unused_value,
                "known": True,
                "value_kind": "money",
                "reason": None,
                "basis": (
                    "선수금 보증 가입 확인 · 미이용 회차 단순 환산(보증 한도는 보증기관 확인 필요)"
                ),
            }
        return {
            "amount": None,
            "known": False,
            "value_kind": "money",
            "reason": "선수금 보증 가입이 확인되지 않았어요",
            "basis": f"보증 상태: {p.contract.prepayment_guarantee.value}",
        }
    if route is Route.SUCCESSOR:
        return {
            "amount": None,
            "known": False,
            "value_kind": "sessions",
            "remaining_sessions": money.remaining_sessions,
            "reason": "금전이 아니라 남은 이용 회차로 비교해요",
            "basis": f"남은 회차 {money.remaining_sessions}회"
            if money.remaining_sessions is not None
            else money.basis,
        }
    # CONSUMER_AGENCY
    return {
        "amount": None,
        "known": False,
        "value_kind": "none",
        "reason": "소비자원은 환급액을 확정해 주지 않아요 — 분쟁·조정 경로",
        "basis": "절차 안내",
    }


def _time_cost_suggestion(entries: list[dict[str, Any]], hourly: int) -> dict[str, Any]:
    known = [e for e in entries if e["known"] and e["amount"] is not None]
    if not known:
        return {
            "hourly_value_krw": hourly,
            "recommendation": "unknown",
            "best_route": None,
            "max_known_amount": None,
            "message": "확인된 회수액이 없어 시간 비용 제안을 하지 않아요",
            "routes": {},
            "user_choice_remains": True,
        }
    per_route = {}
    for e in entries:
        minutes = EFFORT_MINUTES[e["route"]]
        cost = _effort_cost(e["route"], hourly)
        amount = e["amount"]
        per_route[e["route"].value] = {
            "minutes": minutes,
            "time_cost_krw": cost,
            "net_krw": (amount - cost) if amount is not None else None,
        }
    best = max(known, key=lambda e: e["amount"])
    best_net = best["amount"] - _effort_cost(best["route"], hourly)
    if best["amount"] <= SILENT_AMOUNT_THRESHOLD_KRW or best_net <= 0:
        recommendation = "silent_suggestion"
        message = (
            f"확인된 회수액이 {best['amount']:,}원(최대 {ROUTE_LABEL[best['route']]})이라 "
            "시간·노력을 따지면 알림 없이 조용히 안내만 드리는 걸 제안해요. "
            "그래도 원하시면 그대로 진행해요"
        )
    else:
        recommendation = "proceed"
        message = (
            f"최대 확인 금액은 {best['amount']:,}원({ROUTE_LABEL[best['route']]})이에요. "
            f"예상 시간 비용을 빼도 {best_net:,}원 남아요"
        )
    return {
        "hourly_value_krw": hourly,
        "recommendation": recommendation,
        "best_route": best["route"].value,
        "max_known_amount": best["amount"],
        "message": message,
        "routes": per_route,
        "user_choice_remains": True,
    }


def recovery_comparison(
    store, case_id: str, *, hourly_value_krw: int | None = None
) -> dict[str, Any]:
    case = store.get_case(case_id)
    if case is None:
        raise KeyError(case_id)
    p = store.get_pass(case.pass_id)
    if p is None:
        raise KeyError(case.pass_id)
    money = summarize(p)
    excluded = {e.route: e.reason for e in case.excluded_routes}
    resolved = p.resolved_routes()
    filed = p.filed_routes()
    hourly = DEFAULT_HOURLY_VALUE_KRW if hourly_value_krw is None else int(hourly_value_krw)

    entries: list[dict[str, Any]] = []
    for route in Route:
        info = _route_amount(p, route, money)
        in_case = route in case.routes
        excluded_reason = excluded.get(route)
        is_resolved = route in resolved
        available = in_case and not is_resolved and excluded_reason is None
        entries.append(
            {
                "route": route,
                "label": ROUTE_LABEL[route],
                "in_case": in_case,
                "available": available,
                "resolved": is_resolved,
                "filed": route in filed,
                "excluded_reason": excluded_reason,
                **info,
                "time_cost": {
                    "minutes": EFFORT_MINUTES[route],
                    "time_cost_krw": _effort_cost(route, hourly),
                },
            }
        )
    suggestion = _time_cost_suggestion(entries, hourly)
    return {
        "case_id": case_id,
        "pass_id": p.pass_id,
        "decision": str(case.decision.value),
        "routes": entries,
        "sum_allowed": False,
        "sum_note": "서로 다른 경로의 금액은 같은 돈이 아니어서 합산하지 않아요",
        "money": money.model_dump(mode="json"),
        "time_cost": suggestion,
        "user_choice_remains": True,
    }


# ---------------------------------------------------------------- 05-06 분쟁 경로 상세


def _step(n: int, title: str, detail: str) -> dict[str, Any]:
    return {"step": n, "title": title, "detail": detail}


def dispute_routes(store, case_id: str) -> dict[str, Any]:
    """미해결 사건에 대해 지금 쓸 수 있는 다음 기관 경로와 절차를 사실에 근거해 안내한다.

    - 결제 방식·할부 회차·보증 상태처럼 확인된 사실이 있어야 그 경로를 안내한다.
    - 금액을 지어내지 않고, 이미 해결 기록이 있는 경로는 뺀다.
    """
    case = store.get_case(case_id)
    if case is None:
        raise KeyError(case_id)
    p = store.get_pass(case.pass_id)
    if p is None:
        raise KeyError(case.pass_id)
    money = summarize(p)
    if p.is_settled():
        return {
            "case_id": case_id,
            "settled": True,
            "routes": [],
            "note": "이미 해결된 이용권이에요 — 추가 분쟁 경로를 안내하지 않아요",
        }
    resolved = p.resolved_routes()
    filed = p.filed_routes()
    routes: list[dict[str, Any]] = []

    # 1) 사업자(센터) 직접
    routes.append(
        {
            "route": Route.BUSINESS.value,
            "title": "센터(사업자)에 서면 요청",
            "available": Route.BUSINESS not in resolved,
            "already_filed": Route.BUSINESS in filed,
            "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
            if Route.BUSINESS in resolved
            else None,
            "basis": ["사건 요약·요청서 기록"],
            "steps": [
                _step(1, "요청서 다시 보내기", "문자·이메일·우편 등 기록이 남는 방법으로 보내세요"),
                _step(
                    2,
                    "기한 정하기",
                    "돈을 돌려받을 날짜를 정해 적고, 답이 없으면 다음 기관으로 가요",
                ),
                _step(
                    3, "답변 보관", "사업자의 거절·무응답을 캡처해 두세요 (다음 기관에 필요해요)"
                ),
            ],
            "contacts": [],
            "required_docs": ["계약서", "결제 증빙", "보낸 요청서와 답변"],
        }
    )

    # 2) 카드사 — 카드 결제 사실이 있을 때만
    if p.payment.method in (PaymentMethod.CARD_INSTALLMENT, PaymentMethod.CARD_LUMP_SUM):
        dispute = installment_dispute(p)
        if p.payment.method is PaymentMethod.CARD_INSTALLMENT and dispute is not None:
            routes.append(
                {
                    "route": Route.CARD_COMPANY.value,
                    "title": "카드사 할부 항변권 행사",
                    "available": Route.CARD_COMPANY not in resolved,
                    "already_filed": Route.CARD_COMPANY in filed,
                    "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
                    if Route.CARD_COMPANY in resolved
                    else None,
                    "basis": [
                        f"카드 할부 {dispute.months}개월 중 {dispute.paid_count}회 납부",
                        f"남은 할부 {dispute.remaining_count}회",
                    ],
                    "facts": {
                        "remaining_count": dispute.remaining_count,
                        "remaining_amount": dispute.remaining_amount,
                        "next_billing_on": dispute.next_billing_on.isoformat()
                        if dispute.next_billing_on
                        else None,
                    },
                    "steps": [
                        _step(
                            1,
                            "카드사에 할부 항변 의사 밝히기",
                            f"남은 할부 {dispute.remaining_count}회"
                            + (
                                f"({dispute.remaining_amount:,}원)"
                                if dispute.remaining_amount is not None
                                else ""
                            )
                            + " 청구를 멈춰 달라고 요청해요",
                        ),
                        _step(
                            2,
                            "증빙 보내기",
                            "계약서, 결제 전표, 사업자의 서비스 미제공"
                            "(폐업·종료·거절) 자료를 내세요",
                        ),
                        _step(
                            3, "결과 확인", "카드사 심사 결과를 받고, 거절되면 사유를 받아 두세요"
                        ),
                    ],
                    "contacts": [
                        {"name": "카드사 고객센터", "number": "카드 뒷면 번호"},
                        {"name": "금융감독원", "number": "1332"},
                    ],
                    "required_docs": ["계약서", "카드 매출전표", "요청서·거절 답변"],
                    "note": "할부 항변이 인정되는지와 금액은 카드사 약관·심사 결과에 따라 달라요",
                }
            )
        elif p.payment.method is PaymentMethod.CARD_INSTALLMENT:
            routes.append(
                {
                    "route": Route.CARD_COMPANY.value,
                    "title": "카드사 분쟁 조정 문의",
                    "available": False,
                    "already_filed": Route.CARD_COMPANY in filed,
                    "unavailable_reason": "할부를 이미 다 냈어요 — 남은 할부 청구가 없어요",
                    "basis": [
                        "카드 할부 "
                        f"{p.payment.installment.months if p.payment.installment else '?'}개월"
                    ],
                    "steps": [],
                    "contacts": [],
                    "required_docs": [],
                }
            )
        else:
            routes.append(
                {
                    "route": Route.CARD_COMPANY.value,
                    "title": "카드사 결제 취소·분쟁 조정 문의",
                    "available": Route.CARD_COMPANY not in resolved,
                    "already_filed": Route.CARD_COMPANY in filed,
                    "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
                    if Route.CARD_COMPANY in resolved
                    else None,
                    "basis": ["카드 일시불 결제"],
                    "steps": [
                        _step(
                            1, "카드사에 문의", "결제 취소·분쟁 조정 절차와 필요 서류를 물어보세요"
                        ),
                        _step(2, "증빙 제출", "계약서·결제 전표·서비스 미제공 자료를 내세요"),
                    ],
                    "contacts": [
                        {"name": "카드사 고객센터", "number": "카드 뒷면 번호"},
                        {"name": "금융감독원", "number": "1332"},
                    ],
                    "required_docs": ["계약서", "결제 전표", "요청서·거절 답변"],
                    "note": "일시불은 할부 항변 대상이 아닐 수 있어 카드사 안내를 먼저 확인하세요",
                }
            )
    else:
        routes.append(
            {
                "route": Route.CARD_COMPANY.value,
                "title": "카드사 분쟁 경로",
                "available": False,
                "already_filed": False,
                "unavailable_reason": "카드 결제 기록이 없어요",
                "basis": [f"결제 방식: {p.payment.method.value}"],
                "steps": [],
                "contacts": [],
                "required_docs": [],
            }
        )

    # 3) 선수금 보증기관 — 가입이 확인(VERIFIED)됐을 때만
    guarantee = p.contract.prepayment_guarantee
    if guarantee is GuaranteeStatus.VERIFIED:
        routes.append(
            {
                "route": Route.GUARANTOR.value,
                "title": "선수금 보증기관에 보증금 청구",
                "available": Route.GUARANTOR not in resolved,
                "already_filed": Route.GUARANTOR in filed,
                "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
                if Route.GUARANTOR in resolved
                else None,
                "basis": ["선수금 보증 가입 확인"],
                "steps": [
                    _step(
                        1,
                        "보증기관에 사고 접수",
                        "보증증권·가입 사실과 함께 피해 내용을 접수하세요",
                    ),
                    _step(2, "서류 제출", "계약서·결제 증빙·사업자 종료 자료를 내세요"),
                ],
                "contacts": [],
                "required_docs": ["계약서", "결제 증빙", "보증 가입 증빙"],
            }
        )
    else:
        routes.append(
            {
                "route": Route.GUARANTOR.value,
                "title": "선수금 보증기관 경로",
                "available": False,
                "already_filed": False,
                "unavailable_reason": "선수금 보증 가입이 확인되지 않았어요"
                if guarantee in (GuaranteeStatus.UNKNOWN, GuaranteeStatus.NOT_STATED)
                else "계약서에 보증 기재만 있고 실제 가입은 확인되지 않았어요",
                "basis": [f"보증 상태: {guarantee.value}"],
                "steps": [],
                "contacts": [],
                "required_docs": [],
            }
        )

    # 4) 소비자원 1372 — 절차 안내 (금액은 확정하지 않음)
    routes.append(
        {
            "route": Route.CONSUMER_AGENCY.value,
            "title": "한국소비자원 1372 소비자상담센터",
            "available": Route.CONSUMER_AGENCY not in resolved,
            "already_filed": Route.CONSUMER_AGENCY in filed,
            "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
            if Route.CONSUMER_AGENCY in resolved
            else None,
            "basis": ["미해결 사건의 다음 기관 안내"],
            "steps": [
                _step(
                    1, "1372 전화 또는 소비자24 접수", "상담원에게 사건 경위와 요청 내용을 말해요"
                ),
                _step(
                    2, "피해구제 신청", "합의가 안 되면 피해구제를 신청해 조정을 요청할 수 있어요"
                ),
                _step(3, "사업자 답변 확인", "사업자에게 연락이 가고 결과를 안내받아요"),
            ],
            "contacts": [
                {"name": "소비자상담센터", "number": "1372", "hours": "평일 09:00–18:00"},
                {"name": "소비자24", "url": "https://www.consumer.go.kr"},
            ],
            "required_docs": ["계약서·결제 내역", "보낸 요청서·답변(무응답 기록)", "사업자 정보"],
            "note": (
                "소비자원은 환급액을 확정하지 않아요 — 조정은 강제력이 없어 "
                "사업자 동의가 필요할 수 있어요"
            ),
            "estimated_amount": None,
        }
    )

    if Route.SUCCESSOR in case.routes:
        routes.append(
            {
                "route": Route.SUCCESSOR.value,
                "title": "승계 업체에 승계 조건 확인",
                "available": Route.SUCCESSOR not in resolved,
                "already_filed": Route.SUCCESSOR in filed,
                "unavailable_reason": "이미 이 경로는 해결 기록이 있어요"
                if Route.SUCCESSOR in resolved
                else None,
                "basis": ["승계 공지 사건"],
                "steps": [
                    _step(1, "승계 조건 확인", "같은 회차·같은 금액으로 쓸 수 있는지 물어보세요"),
                    _step(2, "거절하면 환급 요청", "승계를 거절하면 환급 요청서를 보내요"),
                ],
                "contacts": [],
                "required_docs": ["기존 계약서", "승계 공지"],
            }
        )

    return {
        "case_id": case_id,
        "pass_id": p.pass_id,
        "settled": False,
        "decision": str(case.decision.value),
        "routes": routes,
        "money": money.model_dump(mode="json"),
        "note": "확인된 사실이 있는 경로만 안내해요. 금액을 모르는 경로는 금액을 적지 않았어요",
    }
