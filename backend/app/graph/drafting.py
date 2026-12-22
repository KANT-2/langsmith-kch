"""요청서 작성기 고르기 — 앱 시작 때 app.state.writer로 올린다.

- OPENAI_API_KEY가 있으면 ai_writer: 요청서 작성 AI(#15 write_requests, 검사·재작성 포함)
- 없으면 rule_writer: 고정 문장을 같은 검사(check_output)·자리표시 채우기(render)에 통과시킨다.
  키가 없어도 데모와 테스트가 같은 경로(검사 → 렌더 → 그래프 저장)로 돈다
- 둘 다 WriterResult(ok, output, issues, attempts)를 돌려준다. ok=False면 그래프가 HOLD

규칙 문장도 금액은 숫자로 쓰지 않고 {{자리표시}}만 쓴다 (서버 값으로 채움).
인용은 이 경로 몫(인용 ID 앞 "<경로>/")만 고른다. 고를 인용이 없으면 missing_info에 남긴다.
"""

from app.agents.request_writer import WriterResult, write_requests
from app.schemas import RequestWriterInput, RequestWriterOutput, Route, WriterDraft
from app.schemas.case import EvidenceItem

from .evidence import MISSING_EVIDENCE
from .writer import DraftWriter, notice_label, suspension_fill, texts_for

RULE_TEXT = {
    Route.CARD_COMPANY: (
        "남은 할부금 지급 거절 요청",
        "{biz} 이용권을 카드 할부로 결제했으나 센터가 운영을 종료해 남은 수업을 받을 수 "
        "없게 되었습니다. {{{{remaining_installment_principal}}}}의 지급 거절을 요청드립니다.",
    ),
    Route.BUSINESS: (
        "계약 해지와 남은 금액 환급 요청",
        "{biz} 이용권 계약의 해지를 요청드립니다. "
        "아직 받지 못한 수업 금액 {{{{unused_value}}}}의 환급을 요청드립니다.",
    ),
    Route.GUARANTOR: (
        "선수금 보증 청구",
        "{biz}의 운영 종료로 남은 수업을 받을 수 없게 되어 선수금 보증에 따른 청구를 요청드립니다.",
    ),
    Route.SUCCESSOR: (
        "회원권 승계 조건 확인 요청",
        "{biz} 회원권 승계 안내를 받았습니다. 남은 수업을 같은 조건으로 이용할 수 있는지 "
        "서면으로 확인을 요청드립니다. 계속 이용과 남은 이용료 환급 가운데 고를 수 있는지도 "
        "함께 알려 주시기를 요청드립니다.",
    ),
}
RULE_SUSPENSION_TEXT = {
    Route.BUSINESS: (
        "휴업 중 남은 횟수 유지 확인 요청",
        "{biz} 휴업 공지를 받았습니다. 공지에 {changes} 내용이 있어 문의드립니다. "
        "남은 수업 횟수가 그대로 유지되는지 서면으로 확인해 주시기를 요청드립니다.{extra}",
    ),
}
RULE_EXPIRY_TEXT = {
    Route.BUSINESS: (
        "이용 기한 단축에 대한 기한 유지·환급 요청",
        "{biz}에서 이용권 이용 기한을 줄인다는 공지({changes})를 받았습니다. "
        "남은 수업을 줄어든 기한 안에 다 쓰기 어려우면, 원래 기한을 유지하거나 쓰지 못하는 횟수에 "
        "해당하는 금액을 환급해 주시기를 서면으로 요청드립니다.",
    ),
}


def rule_output(inp: RequestWriterInput) -> RequestWriterOutput:
    p = inp.pass_record
    biz = f"{p.business.name} {p.business.branch or ''}".strip()
    text = texts_for(inp.case.reasons, RULE_TEXT, RULE_SUSPENSION_TEXT, RULE_EXPIRY_TEXT)
    label = notice_label(inp.case.reasons)
    fill = suspension_fill(inp.facts)
    drafts = []
    for r in inp.routes:
        title, body = text[r]
        ids = [c.citation_id for c in inp.citations if c.citation_id.startswith(f"{r.value}/")]
        drafts.append(
            WriterDraft(
                route=r,
                title=title,
                body=body.format(biz=biz, **fill),
                citation_ids=ids,
                evidence=[EvidenceItem(label=label, source_ref=inp.case.notice_id)],
                missing_info=[] if ids else [MISSING_EVIDENCE],
            )
        )
    return RequestWriterOutput(drafts=drafts)


def rule_writer(inp: RequestWriterInput) -> WriterResult:
    """모델 없이. 고정 문장이라 다시 써 봐야 같으므로 재작성 없이 검사만."""
    return write_requests(inp, generate=lambda _msgs: rule_output(inp), max_rewrites=0)


def ai_writer(inp: RequestWriterInput) -> WriterResult:
    return write_requests(inp)


def make_writer(openai_api_key: str) -> DraftWriter:
    return ai_writer if openai_api_key else rule_writer
