"""요청서 작성기 연결 지점. S01-V06: 작성기가 재작성 한도까지 실패하면 요청서 없이 HOLD.

- DraftWriter(inp) → WriterOutcome. 수아님 #15 `write_requests`(WriterResult)와 같은 모양이라
  #15가 머지되면 app.state.writer에 그대로 꽂는다 (동기 함수면 스레드에서 실행)
- 기본값 template_writer: 고정 문장. 모델 없이 데모가 돌게 하는 자리 채움
- ok=False · 예외 · 입력에 없는 경로 · 빈 출력은 모두 실패. 그래프는 저장하지 않고 HOLD
"""

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.schemas import (
    ReasonCode,
    RequestWriterInput,
    RequestWriterOutput,
    Route,
    WriterDraft,
)
from app.schemas.case import EvidenceItem
from app.verify.money import summarize

MISSING_CITATIONS = "근거 조항 (검색 기능 연결 전)"

DRAFT_TEXT = {
    Route.CARD_COMPANY: (
        "남은 할부금 지급 거절 요청",
        "{biz} 이용권을 신용카드 할부로 결제했으나 센터가 운영을 종료해 남은 수업을 받을 수 "
        "없게 되었습니다. 남은 할부금({principal})의 지급을 거절하고자 요청드립니다.",
    ),
    Route.BUSINESS: (
        "계약 해지와 남은 금액 환급 요청",
        "{biz} 이용권 계약의 해지와, 아직 받지 못한 수업 {remaining}회에 해당하는 금액"
        "({unused})의 환급을 요청드립니다.",
    ),
    Route.GUARANTOR: (
        "선수금 보증 청구",
        "{biz}의 운영 종료로 남은 수업을 받을 수 없게 되어 선수금 보증에 따른 청구를 요청드립니다.",
    ),
    Route.SUCCESSOR: (
        "회원권 승계 조건 확인 요청",
        "{biz} 회원권 승계 안내를 받았습니다. 남은 {remaining}회를 같은 조건으로 이용할 수 있는지 "
        "서면으로 확인을 요청드립니다. 계속 이용과 남은 이용료 환급 가운데 고를 수 있는지도 "
        "함께 알려 주시기를 요청드립니다.",
    ),
}
# 예약·기한에 영향이 확정된 휴업 (S09-B): 센터에 남은 횟수 유지 확인만 (해지·환급 아님)
SUSPENSION_TEXT = {
    Route.BUSINESS: (
        "휴업 중 남은 횟수 유지 확인 요청",
        "{biz} 휴업 공지를 받았습니다. 공지에 {changes} 내용이 있어 문의드립니다. "
        "남은 수업 {remaining}회가 그대로 유지되는지 서면으로 확인해 주시기를 요청드립니다.{extra}",
    ),
}
# 공식 공지로 이용 기한이 줄어 남은 횟수를 다 쓰기 어려울 때 (12/21 나경님 정책 2)
EXPIRY_TEXT = {
    Route.BUSINESS: (
        "이용 기한 단축에 대한 기한 유지·환급 요청",
        "{biz}에서 이용권 이용 기한을 줄인다는 공지({changes})를 받았습니다. "
        "남은 수업 {remaining}회를 줄어든 기한 안에 다 쓰기 어려우면, 원래 기한을 유지하거나 "
        "쓰지 못하는 횟수에 해당하는 금액을 환급해 주시기를 서면으로 요청드립니다.",
    ),
}
NOTICE_LABEL = {
    ReasonCode.EXPIRY_SHORTENED: "이용 기한 단축 공지",
    ReasonCode.SUSPENSION_AFFECTS_AGREEMENT: "휴업 공지",
    ReasonCode.SUCCESSION_NOTICE: "승계 공지",
}


def notice_label(reasons: list[ReasonCode]) -> str:
    """요청서 증빙에 붙일 공지 이름 (판정 이유로 고름)."""
    return next((NOTICE_LABEL[r] for r in reasons if r in NOTICE_LABEL), "운영 종료 공지")


def suspension_fill(facts: list[str]) -> dict[str, str]:
    """휴업 요청서 빈자리: 공지에 확정으로 적힌 변경(facts)만 쓴다 (PM 12/18)."""
    extra = ""
    if any("이용 기한" in f for f in facts):
        extra += " 이용 기한을 줄이는 내용은 다시 검토해 주시기를 요청드립니다."
    if any(f.startswith("예약") for f in facts):
        extra += " 취소된 예약을 다른 날로 옮길 수 있는지도 알려 주시기를 요청드립니다."
    return {"changes": ", ".join(facts) or "이용 조건이 바뀐다는", "extra": extra}


def texts_for(
    reasons: list[ReasonCode], base: dict, suspension: dict, expiry: dict | None = None
) -> dict:
    """판정 이유에 맞는 경로별 문장표. 영향 있는 휴업·기한 단축이면 그 문장을 먼저 쓴다."""
    if expiry is not None and ReasonCode.EXPIRY_SHORTENED in reasons:
        return {**base, **expiry}
    if ReasonCode.SUSPENSION_AFFECTS_AGREEMENT in reasons:
        return {**base, **suspension}
    return base


@dataclass
class WriterOutcome:
    ok: bool
    output: RequestWriterOutput | None
    issues: list[str] = field(default_factory=list)
    attempts: int = 0


DraftWriter = Callable[[RequestWriterInput], "WriterOutcome | Awaitable[WriterOutcome]"]


def _won(v: int | None) -> str:
    return "확인 필요" if v is None else f"{v:,}원"


def template_writer(inp: RequestWriterInput) -> WriterOutcome:
    p = inp.pass_record
    money = summarize(p)
    fill = {
        "biz": f"{p.business.name} {p.business.branch or ''}".strip(),
        "remaining": money.remaining_sessions,
        "unused": _won(money.unused_value),
        "principal": _won(money.remaining_installment_principal),
        **suspension_fill(inp.facts),
    }
    text = texts_for(inp.case.reasons, DRAFT_TEXT, SUSPENSION_TEXT, EXPIRY_TEXT)
    label = notice_label(inp.case.reasons)
    drafts = [
        WriterDraft(
            route=r,
            title=text[r][0],
            body=text[r][1].format(**fill),
            evidence=[EvidenceItem(label=label, source_ref=inp.case.notice_id)],
            missing_info=[MISSING_CITATIONS],
        )
        for r in inp.routes
    ]
    return WriterOutcome(ok=True, output=RequestWriterOutput(drafts=drafts), attempts=1)


async def write(writer: DraftWriter, inp: RequestWriterInput) -> WriterOutcome:
    """작성기를 부르고 결과를 한 번 더 확인한다. 실패는 예외 대신 ok=False로."""
    try:
        if inspect.iscoroutinefunction(writer):
            res = await writer(inp)
        else:
            res = await asyncio.to_thread(writer, inp)
            if inspect.isawaitable(res):
                res = await res
    except Exception as e:  # 작성기 오류도 요청서 없이 보류
        return WriterOutcome(ok=False, output=None, issues=[f"작성기 오류: {type(e).__name__}"])
    ok, out = bool(getattr(res, "ok", False)), getattr(res, "output", None)
    issues = list(getattr(res, "issues", []) or [])
    attempts = int(getattr(res, "attempts", 0) or 0)
    if ok and not isinstance(out, RequestWriterOutput):
        ok, issues = False, [*issues, "작성기 출력 형식이 맞지 않음"]
    if ok and out is not None:
        if out.unexpected_routes(inp) or {d.route for d in out.drafts} != set(inp.routes):
            ok, issues = False, [*issues, "작성기 출력의 경로가 판정과 다름"]
        elif out.unknown_citation_ids(inp):
            ok, issues = False, [*issues, "입력에 없는 인용을 씀"]
    return WriterOutcome(ok=ok, output=out if ok else None, issues=issues, attempts=attempts)
