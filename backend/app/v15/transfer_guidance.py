"""개인 간 양도 전용 근거 검색과 확인 요청서. 외부 호출이나 발송 없음."""

from datetime import date

from app.v15.common import law_ref

# 별도 색인에 없는 법령은 원문 링크와 적용 범위를 함께 관리한다. 원문 인용이 아닌 요약.
_STATUTES = {
    "business_transfer": [
        (
            "sports:27-1",
            "체육시설법",
            "제27조 제1항",
            "2026-12-03",
            "https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1027836899",
            (
                "체육시설업 양도 때의 권리·의무 승계 규정이에요. "
                "제17조에 따라 모집한 회원인지와 영업 양도 사실을 "
                "확인해 주세요. 개인 간 거래 허용 근거로 쓸 수 "
                "없어요."
            ),
        ),
    ],
    "refused": [
        (
            "civil:544",
            "민법",
            "제544조",
            "2026-03-17",
            "https://www.law.go.kr/LSW/lsLinkProc.do?joNo=054400&lsClsCd=L&lsId=001706&lsNm=%EB%AF%BC%EB%B2%95&mode=4",
            (
                "누가 명의 변경을 약속했는지 확인해 주세요. 이행 지체로"
                " 계약을 해제하려면 원칙적으로 상당한 기간을 주고 이행을"
                " 요구해야 해요. 미리 거절 의사를 밝힌 경우는 달라요."
            ),
        ),
        (
            "civil:548",
            "민법",
            "제548조",
            "2026-03-17",
            "https://www.law.go.kr/lsLinkProc.do?chrClsCd=010202&joNo=054800&lsNm=%EB%AF%BC%EB%B2%95&mode=10",
            (
                "계약을 적법하게 해제하면 당사자 사이에 원상회복 문제가 "
                "생겨요. 센터의 거절만으로 해제나 환급이 확정되지는 "
                "않아요."
            ),
        ),
    ],
}


def guidance(
    role: str,
    situation: str,
    day: date,
    payment_made: bool | None,
    payment_stage: str | None,
    registered: bool | None,
    duration_only: bool,
) -> dict:
    buyer = role == "buyer"
    refs = []
    questions = []

    def retrieve(source, key, question):
        article_id = f"{source}:{key}"
        ref = law_ref(source, [article_id], as_of=day)
        if (
            ref.get("in_force")
            and ref.get("url")
            and any(a["article_id"] == article_id and a.get("text") for a in ref["articles"])
        ):
            refs.append(ref)
            questions.append({"id": article_id, "text": question})

    if situation != "business_transfer":
        retrieve(
            "yoga_pilates_terms",
            "art4-p6",
            "센터 동의와 세 사람이 함께 작성한 양도계약서가 있나요?",
        )
    if situation in ("closed", "interrupted"):
        retrieve(
            "yoga_pilates_terms",
            "art12-p1",
            "휴업이나 폐업을 공지한 날과 운영을 중단한 날은 언제인가요?",
        )
        retrieve("yoga_pilates_terms", "art12-p2", "보증보험이 있다면 보장 내용을 알려 주세요.")
    if situation in ("closed", "refund"):
        retrieve("yoga_pilates_terms", "art9-p1", "계약 해지 사유와 환급 계산 기준을 알려 주세요.")
        retrieve(
            "dispute_criteria_sports",
            "art4-i2",
            ("이용을 시작한 뒤 업체 사정으로 해지한다면 남은 이용료를 어떻게 계산하나요?"),
        )
    for key, title, article, start, url, summary in _STATUTES.get(situation, []):
        if day >= date.fromisoformat(start):
            refs.append(
                {
                    "source_id": key,
                    "title": title,
                    "url": url,
                    "applied_as_of": day.isoformat(),
                    "in_force": True,
                    "effective_from": start,
                    "kind": "summary",
                    "articles": [{"article_id": key, "article": article, "text": summary}],
                }
            )
    issue = {
        "interrupted": "휴업인지, 언제 다시 이용할 수 있는지, 만료일이 연장되는지 알려 주세요.",
        "unreachable": "상대방과 연락이 닿지 않아요. 명의 변경이 접수됐는지 확인해 주세요.",
        "normal": "명의 변경 절차와 수수료, 부담할 사람을 알려 주세요.",
        "business_transfer": (
            "운영자가 바뀐 날짜와 기존 이용권을 이어받는 업체, 환불 담당자를 알려 주세요."
        ),
        "refused": (
            "명의 변경을 거절한 이유와 관련 조항, 다시 신청할 방법을 서면으로 알려 주세요."
        ),
        "closed": "폐업 후 남은 이용료의 환급 대상과 신청 창구를 알려 주세요.",
        "refund": "양도 후 환불을 신청할 사람과 실제 환급받을 사람, 금액을 알려 주세요.",
    }[situation]
    center = "이용권을 넘겨받는 쪽이에요. " if buyer else "이용권을 넘기는 쪽이에요. "
    if situation == "business_transfer":
        center = "기존 이용권을 확인하고 싶어요. "
    if registered and situation == "normal":
        issue = "명의 변경일과 변경 후 이용 조건을 서면으로 알려 주세요."
    usage = "남은 기간과" if duration_only else "남은 횟수와"
    center += f"본인 확인 후 {usage} 만료일을 알려 주세요. " + issue
    other = (
        "개인정보를 가린 원계약서와 센터 동의 기록을 보여 주실 수 있나요?"
        if buyer
        else "센터와 함께 명의 변경일과 남은 이용 조건을 확인해 주시겠어요?"
    )
    if situation in ("closed", "refund"):
        other = "양도계약서를 확인하고 센터 환급금과 거래 대금은 따로 정산해요."
    elif registered is True and situation != "refused":
        other = "명의 변경 확인서와 입금 기록을 함께 대조해요."
    elif payment_made is True and payment_stage != "partial":
        other += (
            " 이미 보낸 돈의 반환 조건과 날짜도 알려 주세요."
            if buyer
            else " 이미 받은 돈의 반환 조건과 날짜를 함께 정해요."
        )
    elif payment_stage == "partial":
        other += " 추가 입금 전 거래 조건을 다시 확인해요."
    elif payment_made is False:
        other += " 명의 변경이 안 될 경우 대금 반환 방법도 함께 정해요."
    else:
        other += " 입금 여부와 거래 조건을 함께 확인해요."
    if payment_stage == "partial":
        other += (
            " 이미 보낸 돈과 남은 금액, 잔금 지급일을 확인해 주세요."
            if buyer
            else " 이미 받은 돈을 제외한 잔금과 지급일을 확인해 주세요."
        )
    elif registered and payment_stage == "none" and not buyer:
        other += " 아직 입금이 확인되지 않았어요. 지급 예정일을 알려 주세요."
    if situation == "refused" and any(ref["source_id"] == "civil:544" for ref in refs):
        other += (
            " 약속한 명의 변경을 언제까지 마칠 수 있는지 알려 주세요."
            if buyer
            else " 센터가 거절한 이유를 함께 확인해요."
        )
    if situation == "unreachable":
        other += " 답변 가능한 날짜를 문자로 남겨 주세요."
    drafts = [{"to": "센터", "text": center + " " + " ".join(q["text"] for q in questions)}]
    if situation != "business_transfer":
        drafts.append({"to": "판매자" if buyer else "구매자", "text": other})
    return {
        "legal_basis": refs,
        "questions": questions,
        "drafts": drafts,
        "next_step": _next_step(role, situation, registered, payment_stage, payment_made),
        "refund_note": "기존 계약을 이어받은 업체와 환불 담당자를 서면으로 확인해 주세요."
        if situation == "business_transfer"
        else (
            "센터 이용료는 원계약과 명의 이전 기록을, 개인 간 거래"
            " 대금은 두 분의 합의와 입금 내역을 확인해 주세요. "
            "누가 얼마를 돌려줄지는 아직 정해지지 않았어요."
        ),
    }


def _next_step(role, situation, registered, payment_stage, payment_made):
    buyer = role == "buyer"
    if situation == "business_transfer":
        return "새 운영자에게 기존 계약을 이어받았는지 서면으로 물어보세요."
    if situation == "interrupted":
        return "휴업 기간에 이용하지 못한 날짜와 재개 일정을 기록해 주세요."
    if situation in ("closed", "refund"):
        return (
            "센터에 환급받을 사람이 누구인지 물어보고 판매자와 거래 내역을 대조해 주세요."
            if buyer
            else "원래 결제 수단으로 환급되는지 확인하고 구매자와 정산 방법을 정해 주세요."
        )
    if situation in ("refused", "unreachable"):
        return (
            "입금 내역과 약속한 내용을 대조하고 판매자에게 서면 답변을 요청해 주세요."
            if buyer
            else "센터 답변과 실제 입금 내역을 정리해 구매자에게 알려 주세요."
        )
    if registered:
        if buyer:
            return "내 이름으로 예약할 수 있는지 확인하고 변경 확인서를 받아 두세요."
        if payment_stage in ("none", "partial"):
            return "입금 화면 캡처에만 의존하지 말고 내 계좌에서 실제 입금액을 확인해 주세요."
        return "이용권이 내 이름에서 빠졌는지, 자동결제가 남아 있는지 확인해 주세요."
    if buyer and payment_stage == "partial":
        return "잔금은 보내지 말고, 센터에 명의 변경이 되는지 먼저 확인해 주세요."
    if buyer and payment_made:
        return "센터에 명의 변경이 접수됐는지 확인하고, 변경 날짜를 서면으로 받아 주세요."
    if buyer:
        return "센터에 직접 조건을 확인할 때까지 송금을 보류해 주세요."
    return "센터에 변경 절차와 수수료 부담을 물어보고 구매자와 서면으로 정해 주세요."
