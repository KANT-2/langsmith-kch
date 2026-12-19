"""S17 지급 제안 검토용 소규모 공식 원문 검색.

원문은 고정된 검토 시점의 발췌이며, 사건에 실제 적용되는지 법률 결론을 내리지 않는다.
기준일이 수록 범위를 벗어나거나 질문 주제가 불분명하면 근거 없음을 반환한다.
"""

import hashlib
import re
from datetime import date

SOURCES = (
    {
        "id": "door_to_door_act:art32-p1",
        "title": "방문판매 등에 관한 법률 제32조 제1항",
        "url": "https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1033985843",
        "kind": "law",
        "issuer": "대한민국 국회",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "법률 제22044호",
        "effective_from": "2026-10-02",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("refund_calculation",),
        "terms": ("환급", "환불", "해지", "위약금", "공제"),
        "text": (
            "계속거래업자등은 자신의 책임이 없는 사유로 계속거래등의 계약이 해지 또는 해제된 경우 "
            "소비자에게 해지 또는 해제로 발생하는 손실을 현저하게 초과하는 위약금을 "
            "청구하여서는 아니 되고, 가입비나 그 밖에 명칭에 상관없이 실제 공급된 "
            "재화등의 대가를 초과하여 수령한 대금의 환급을 부당하게 거부하여서는 아니 된다."
        ),
        "quote": "소비자에게 해지 또는 해제로 발생하는 손실을 현저하게 초과하는 위약금을 청구하여서는 아니 되고",  # noqa: E501
        "condition": "계속거래 해당 여부와 사업자의 책임이 없는 해지·해제인지, 실제 공급 내역을 확인",  # noqa: E501
    },
    {
        "id": "civil_code:art466",
        "title": "민법 제466조 대물변제",
        "url": "https://www.law.go.kr/LSW/lsSideInfoP.do?docCls=jo&joBrNo=00&joNo=0466&lsiSeq=284415&urlMode=lsScJoRltInfoR",  # noqa: E501
        "kind": "law",
        "issuer": "대한민국 국회",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "법률 제21454호",
        "effective_from": "2026-03-17",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("noncash",),
        "terms": ("현물", "상품권", "대물", "다른방식", "물건"),
        "text": (
            "채무자가 채권자의 승낙을 얻어 본래의 채무이행에 갈음하여 "
            "다른 급여를 한 때에는 변제와 같은 효력이 있다."
        ),
        "quote": (
            "채무자가 채권자의 승낙을 얻어 본래의 채무이행에 갈음하여 "
            "다른 급여를 한 때에는 변제와 같은 효력이 있다."
        ),
        "condition": (
            "원래의 금전 채무를 다른 급부로 대체하는지, 소비자가 승낙했고 실제 이행됐는지 확인"
        ),
    },
    {
        "id": "door_to_door_act:art32-p3",
        "title": "방문판매 등에 관한 법률 제32조 제3항",
        "url": "https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1033985843",
        "kind": "law",
        "issuer": "대한민국 국회",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "법률 제22044호",
        "effective_from": "2026-10-02",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("installments", "additional"),
        "terms": ("분할", "나눠", "나누", "개월", "추가", "늦게", "지연", "갚"),
        "text": (
            "이 경우 환급이 지연되는 경우에는 총리령으로 정하는 지연기간에 대한 "
            "지연배상금을 함께 환급하여야 한다."
        ),
        "quote": (
            "이 경우 환급이 지연되는 경우에는 총리령으로 정하는 지연기간에 대한 "
            "지연배상금을 함께 환급하여야 한다."
        ),
        "condition": "계속거래 해당 여부와 제32조 제3항의 적용 요건, 해지 사유와 지연을 확인",
    },
    {
        "id": "civil_code:art387-p1",
        "title": "민법 제387조 제1항 이행기와 이행지체",
        "url": "https://www.law.go.kr/LSW/lsLinkProc.do?joNo=038700&lsClsCd=L&lsId=001706&mode=4",
        "kind": "law",
        "issuer": "대한민국 국회",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "법률 제21454호",
        "effective_from": "2026-03-17",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("installments",),
        "terms": ("분할", "나눠", "기한", "지급일", "지연"),
        "text": "채무이행의 확정한 기한이 있는 경우에는 채무자는 기한이 도래한 때로부터 지체책임이 있다.",  # noqa: E501
        "quote": "채무이행의 확정한 기한이 있는 경우에는 채무자는 기한이 도래한 때로부터 지체책임이 있다.",  # noqa: E501
        "condition": "회차별 확정 기한, 실제 지급 사실 및 적용되는 특별 규정을 확인",
    },
    {
        "id": "civil_code:art479-p1",
        "title": "민법 제479조 제1항 비용·이자·원본에 대한 변제충당",
        "url": "https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1026932443",
        "kind": "law",
        "issuer": "대한민국 국회",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "법률 제21454호",
        "effective_from": "2026-03-17",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("additional",),
        "terms": ("이자", "비용", "원금", "충당", "추가"),
        "text": (
            "채무자가 1개 또는 수개의 채무의 비용 및 이자를 지급할 경우에 변제자가 "
            "그 전부를 소멸하게 하지 못한 급여를 한 때에는 비용, 이자, 원본의 순서로 변제에 충당하여야 한다."  # noqa: E501
        ),
        "quote": (
            "채무자가 1개 또는 수개의 채무의 비용 및 이자를 지급할 경우에 변제자가 "
            "그 전부를 소멸하게 하지 못한 급여를 한 때에는 비용, 이자, 원본의 순서로 변제에 충당하여야 한다."  # noqa: E501
        ),
        "condition": "비용·이자가 실제로 발생했고 해당 충당 규칙이 적용되는지 별도로 검토",
    },
    {
        "id": "door_to_door_rule:art22",
        "title": "방문판매법 시행규칙 제22조",
        "url": "https://law.go.kr/LSW/lsLinkCommonInfo.do?lspttninfSeq=58608",
        "kind": "regulation",
        "issuer": "국무총리",
        "license": "법령 원문, 저작권법 제7조 제1호 검토",
        "version": "총리령 제2101호",
        "effective_from": "2026-03-17",
        "effective_until": None,
        "checked_through": "2026-12-18",
        "topics": ("installments", "additional"),
        "terms": ("분할", "나눠", "나누", "개월", "추가", "늦게", "지연", "갚"),
        "text": (
            "법 제32조제3항 후단에서 “총리령으로 정하는 지연기간”이란 "
            "3영업일 이상 지연된 경우의 그 지연일수를 말한다."
        ),
        "quote": (
            "법 제32조제3항 후단에서 “총리령으로 정하는 지연기간”이란 "
            "3영업일 이상 지연된 경우의 그 지연일수를 말한다."
        ),
        "condition": "법 제32조 제3항 후단에 해당하는 지연인지와 기산점을 별도로 확인",
    },
)

# 사례는 해당 사건의 판단이며, 공공기관 원문의 재사용 조건을 확인하지 못해 링크와 자체 요약만 둔다.
CASES = (
    {
        "id": "kca:fitness-2025-02-13",
        "title": "헬스장 이용 계약의 중도해지 및 잔여대금 환급 요구",
        "url": "https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1003817065",  # noqa: E501
        "listed_updated_at": "2025-02-13",
        "topics": ("refund_calculation",),
        "summary": "헬스장 계약 해지에서 운영 시간 변경과 환급 산정 기준을 다룬 개별 조정 사례예요.",  # noqa: E501
        "condition": "당시 계약·이용기간·해지 사유와 현재 사건의 차이를 확인해요.",
        "license": "원문 재사용 조건 미확인, 링크와 자체 요약만 제공",
    },
    {
        "id": "kca:pt-2025-07-03",
        "title": "PT 강습 계약 해지에 따른 잔여 대금 환급 요구",
        "url": "https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1003892039",  # noqa: E501
        "listed_updated_at": "2025-07-03",
        "topics": ("additional", "refund_calculation"),
        "summary": "PT 계약 환급과 지연손해금 주장을 다룬 개별 조정 사례예요.",
        "condition": "지연 사유·기산점·적용 이율은 이 사례와 별도로 확인해요.",
        "license": "원문 재사용 조건 미확인, 링크와 자체 요약만 제공",
    },
)


def retrieve_cases(topics, as_of, cases=CASES):
    checked = date(2026, 12, 18)
    if as_of > checked:
        return []
    return [
        {**case, "checked_through": checked.isoformat(), "applicability": "analogy_only"}
        for case in cases
        if date.fromisoformat(case["listed_updated_at"]) <= as_of
        and set(case["topics"]).intersection(topics)
    ]


def retrieve(question, topics, as_of, sources=SOURCES):
    """원문 부분 일치·자료 유형·시행 구간·확인일을 검증하고 후보만 반환한다."""
    query = re.sub(r"\s+", "", question)
    result = []
    for source in sources:
        start = date.fromisoformat(source["effective_from"])
        end = date.fromisoformat(source["effective_until"]) if source["effective_until"] else None
        checked = date.fromisoformat(source["checked_through"])
        if source["kind"] not in ("law", "regulation"):
            continue
        if as_of < start or (end and as_of >= end) or as_of > checked:
            continue
        if not set(source["topics"]).intersection(topics):
            continue
        if not source["quote"] or source["quote"] not in source["text"]:
            continue
        score = sum(term in query for term in source["terms"])
        result.append(
            {
                **{
                    k: source[k]
                    for k in (
                        "id",
                        "title",
                        "url",
                        "kind",
                        "issuer",
                        "license",
                        "version",
                        "effective_from",
                        "effective_until",
                        "checked_through",
                        "quote",
                        "condition",
                    )
                },
                "source_hash": hashlib.sha256(source["text"].encode("utf-8")).hexdigest(),
                "score": score,
                "applicability": "needs_review",
            }
        )
    return sorted(result, key=lambda row: (-row["score"], row["id"]))


def review_plan(body):
    q = re.sub(r"\s+", "", body.question)
    topics = set()
    if body.installments or any(w in q for w in ("분할", "나눠", "나누", "개월")):
        topics.add("installments")
    if (
        body.original_amount is not None
        and body.offered_total is not None
        and body.offered_total > body.original_amount
    ) or "추가" in q:
        topics.add("additional")
    if body.noncash_value is not None or any(
        w in q for w in ("현물", "상품권", "다른방식", "대물", "물건")
    ):
        topics.add("noncash")
    if any(w in q for w in ("환급액산정", "환불액계산", "환급금계산", "위약금공제", "환급산정")):
        topics.add("refund_calculation")
    citations = retrieve(body.question, topics, body.as_of)
    cases = retrieve_cases(topics, body.as_of)
    warnings = []
    if body.installments and body.offered_total is not None:
        difference = body.offered_total - sum(body.installments)
        if difference:
            warnings.append(f"제안 총액과 회차 합계가 {abs(difference):,}원 달라요.")
    if body.installments and not body.installment_dates:
        warnings.append("회차별 지급일은 아직 확인되지 않았어요.")
    if body.cash_amount is not None and body.noncash_value is not None:
        if (
            body.offered_total is not None
            and body.cash_amount + body.noncash_value != body.offered_total
        ):
            warnings.append("현금과 다른 방식의 금액 합계가 제안 총액과 달라요.")
    if "noncash" in topics:
        warnings.append("다른 방식의 수령은 동의·실제 이행과 가치를 따로 확인해요.")
    if body.acceptance != "accepted":
        warnings.append("이 제안을 수락한 사실이 확인되지 않았어요.")
    if body.noncash_received != "received" and "noncash" in topics:
        warnings.append("다른 방식으로 실제 받은 내역은 확인되지 않았어요.")
    if not citations:
        warnings.append("이 상황과 기준일에 확인된 근거가 부족해 법적 판단을 보류해요.")
    return {
        "topics": sorted(topics),
        "citations": citations,
        "cases": cases,
        "warnings": warnings,
        "decision": "HOLD",
        "as_of": body.as_of.isoformat(),
        "original_amount": body.original_amount,
        "offered_total": body.offered_total,
        "installment_sum": sum(body.installments) if body.installments else None,
        "offered_difference": (
            body.offered_total - body.original_amount
            if body.offered_total is not None and body.original_amount is not None
            else None
        ),
        "accepted": body.acceptance,
        "recorded_receipt": False,
        "consumer_agency": {
            "title": "한국소비자원 피해구제 절차",
            "url": "https://www.kca.go.kr/odr/pg/ma/pgProcssInfo.do",
            "note": "일반 절차 링크. 해당 사건의 접수 가능 여부는 별도 확인이 필요해요.",
        },
    }
