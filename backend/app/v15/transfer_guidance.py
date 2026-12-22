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


def guidance(role: str, situation: str, day: date, payment_made: bool | None) -> dict:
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
    if situation == "closed":
        retrieve("yoga_pilates_terms", "art12-p1", "폐업 공지일과 실제 영업 종료일은 언제인가요?")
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
    center += "현재 등록 명의와 남은 횟수, 만료일을 확인해 주세요. " + issue
    other = (
        "개인정보를 가린 원계약서와 센터 동의 기록을 보여 주실 수 있나요?"
        if buyer
        else "센터와 함께 명의 변경일과 남은 이용 조건을 확인해 주시겠어요?"
    )
    if situation in ("closed", "refund"):
        other = "양도계약서를 확인하고 센터 환급금과 거래 대금은 따로 정산해요."
    elif payment_made is True:
        other += (
            " 이미 보낸 돈의 반환 조건과 날짜도 알려 주세요."
            if buyer
            else " 이미 받은 돈의 반환 조건과 날짜를 함께 정해요."
        )
    else:
        other += " 거래 전에 명의 변경이 안 될 경우 대금 반환 방법도 함께 정해요."
    if situation == "refused" and any(ref["source_id"] == "civil:544" for ref in refs):
        other += (
            " 약속한 명의 변경을 언제까지 마칠 수 있는지 알려 주세요."
            if buyer
            else " 센터가 거절한 이유를 함께 확인해요."
        )
    drafts = [{"to": "센터", "text": center + " " + " ".join(q["text"] for q in questions)}]
    if situation != "business_transfer":
        drafts.append({"to": "판매자" if buyer else "구매자", "text": other})
    return {
        "legal_basis": refs,
        "questions": questions,
        "drafts": drafts,
        "refund_note": "기존 계약을 이어받은 업체와 환불 담당자를 서면으로 확인해 주세요."
        if situation == "business_transfer"
        else (
            "센터 이용료는 원계약과 명의 이전 기록을, 개인 간 거래"
            " 대금은 두 분의 합의와 입금 내역을 확인해 주세요. "
            "누가 얼마를 돌려줄지는 아직 정해지지 않았어요."
        ),
    }
