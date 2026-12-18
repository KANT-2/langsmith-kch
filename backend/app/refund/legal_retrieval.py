"""S17 지급 제안 검토용 소규모 공식 원문 검색.

원문은 고정된 검토 시점의 발췌이며, 사건에 실제 적용되는지 법률 결론을 내리지 않는다.
기준일이 수록 범위를 벗어나거나 질문 주제가 불분명하면 근거 없음을 반환한다.
"""

import hashlib
import re
from datetime import date

SOURCES = (
    {
        "id": "civil_code:art466",
        "title": "민법 제466조 대물변제",
        "url": "https://www.law.go.kr/LSW/lsSideInfoP.do?docCls=jo&joBrNo=00&joNo=0466&lsiSeq=284415&urlMode=lsScJoRltInfoR",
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
    citations = retrieve(body.question, topics, body.as_of)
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
        "case_reference": {
            "title": "한국소비자원 헬스장 이용 계약 중도해지 조정 사례",
            "url": "https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1003817065",
            "note": "사실관계가 다른 개별 사례예요. 현재 환불 방식의 적법성을 보장하지 않아요.",
        },
    }
