"""가짜 파이프라인 — AI 없이 고정 규칙으로 사건을 만든다 (12/15 결정).

화면·승인·SSE를 먼저 붙이기 위한 임시 판단이다. 진짜 그래프(LangGraph + Deep Agents)가 생기면
run()만 바꾼다. 공지 분류는 단어 몇 개로 흉내 낸다 → PM의 분류기로 교체.

정정·순서 규칙 (S03, 리뷰 004):
- "관련 공지" = 종료·승계 공지, 또는 정정 공지(corrects_notice_id)
  휴업·기타·소문은 관련 공지가 아니다
- 관련 공지만 이용권의 기준 공지(store.relevant_notice)를 바꾸고, 그때 대기 중 요청서를 무효로 한다
- 기준 공지는 접수 순서(seq)로만 앞으로 간다. 늦게 끝난 옛 공지가 새 공지를 덮지 않는다
- 요청서를 저장하기 직전에 내 공지가 아직 기준 공지인지 다시 본다. 아니면 요청서를 만들지 않는다
"""

import asyncio
import logging
import re
from enum import StrEnum

from app.approval import snapshot
from app.approval.store import InMemoryStore, SessionClosed, new_id, now
from app.schemas import (
    Case,
    Decision,
    Draft,
    DraftStatus,
    EvidenceItem,
    Notice,
    NoticeClassification,
    NoticeType,
    Pass,
    ProgressStep,
    ReasonCode,
    RecordKind,
    Route,
)
from app.verify.money import summarize
from app.verify.routes import plan_routes

S = ProgressStep
MISSING_CITATIONS = "근거 조항 (검색 기능 연결 전)"
log = logging.getLogger(__name__)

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
        "회원권 승계 이용 확인 요청",
        "{biz} 회원권 승계 안내를 받았습니다. 남은 {remaining}회를 같은 조건으로 이용할 수 있는지 "
        "확인을 요청드립니다.",
    ),
}


def _classify(body: str) -> NoticeClassification:
    """임시 분류. 단어로만 본다."""
    rumor = any(w in body for w in ("한대", "한다더", "라던데", "들었"))
    if "승계" in body:
        t = NoticeType.TRANSFER
    elif "휴업" in body or "쉽니다" in body:
        t = NoticeType.SUSPENSION
    elif any(w in body for w in ("종료", "폐업", "문을 닫")):
        t = NoticeType.RUMOR if rumor else NoticeType.CLOSURE
    else:
        t = NoticeType.OTHER
    return NoticeClassification(
        notice_type=t, is_official=not rumor, evidence_quote=body.strip()[:80]
    )


def _won(v: int | None) -> str:
    return "확인 필요" if v is None else f"{v:,}원"


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


# '점'으로 끝나지만 지점이 아닌 흔한 낱말. 불필요한 HOLD(확인 질문)를 줄이는 용도일 뿐,
# 목록에 없는 낱말이 와도 SILENT로 가지는 않는다 (본문 추정은 OTHER로 단정하지 않음).
_NOT_BRANCH = frozenset(
    "문제점 장점 단점 시점 관점 요점 중점 쟁점 허점 약점 강점 초점 정점 결점 기점 거점 원점 "
    "만점 종점 개선점 공통점 차이점 유의점 주의점 출발점 접점 지점 상점 매점 점 보완점 기준점 "
    "미비점 한계점 취약점 불편점 맹점 교차점 분기점 반환점 전환점 변곡점".split()
)
_PARTICLE = r"(?:은|는|이|가|의|에|에서|도|과|와|으로|로|을|를|입니다|이에요|만)?"
_BRANCH_WORD = re.compile(r"^([가-힣A-Za-z0-9]{1,8}?점)" + _PARTICLE + "$")
_PUNCT = ".,!?·()[]\"'“”‘’:;~"


class BranchMatch(StrEnum):
    MINE = "mine"  # 내 지점 공지 (또는 지점 언급 없음)
    OTHER = "other"  # 분명히 다른 지점: 명시 branch_text·business_id가 다를 때만 → SILENT
    UNCLEAR = "unclear"  # 본문에 다른 지점 같은 낱말이 있음 → HOLD (확인 질문)


def _branch_words(body: str) -> list[str]:
    """띄어쓰기 단위로 'OO점'(+조사) 모양의 낱말만 뽑는다. 흔한 일반 낱말은 뺀다."""
    out = []
    for tok in body.split():
        m = _BRANCH_WORD.match(tok.strip(_PUNCT))
        if m and m.group(1) not in _NOT_BRANCH:
            out.append(m.group(1))
    return out


def _named_branches(business_name: str, body: str) -> set[str]:
    """업체명에 바로 붙거나(A필라테스강남점) 업체명 다음 낱말인(A필라테스 강남점) 지점만.

    띄어쓰기를 지우지 않고 낱말 단위로 본다. "A필라테스 시설 문제점으로"는 업체명 다음 낱말이
    '시설'이라 지점이 아니다 (리뷰 004 라운드 3).
    """
    name, found = _norm(business_name), set()
    toks = [t.strip(_PUNCT) for t in body.split()]
    for i, tok in enumerate(toks):
        if not tok.startswith(name):
            continue
        rest = tok[len(name) :] or (toks[i + 1] if i + 1 < len(toks) else "")
        m = _BRANCH_WORD.match(rest)
        if m and m.group(1) not in _NOT_BRANCH:
            found.add(m.group(1))
    return found


def _branch_match(p: Pass, n: Notice) -> BranchMatch:
    """공지가 내 지점 것인지.

    SILENT(OTHER)는 구조화된 근거(business_id, branch_text)가 다를 때만. 본문 글자만 보고
    다른 지점으로 단정하지 않는다 — 낱말 목록은 끝이 없어서 (리뷰 004 라운드 4, 사용자 결정).
    본문에 다른 지점 같은 낱말이 있으면 UNCLEAR → HOLD로 사용자에게 묻는다.
    """
    if n.business_id not in (None, p.business.business_id):
        return BranchMatch.OTHER
    mine = p.business.branch
    if not mine:
        return BranchMatch.MINE
    if n.branch_text:
        same = _norm(n.branch_text) == _norm(mine)
        return BranchMatch.MINE if same else BranchMatch.OTHER
    if _norm(mine) in _norm(n.body):
        return BranchMatch.MINE  # 내 지점 이름이 있으면 다른 지점과 함께 적혀 있어도 내 공지
    if _named_branches(p.business.name, n.body) or _branch_words(n.body):
        return BranchMatch.UNCLEAR  # "A필라테스 강남점 …", "강남점 …" 모두 확인 질문
    return BranchMatch.MINE


def _relevant(n: Notice, cls: NoticeClassification) -> bool:
    return n.corrects_notice_id is not None or cls.notice_type in (
        NoticeType.CLOSURE,
        NoticeType.TRANSFER,
    )


def _invalidate_pending(store: InMemoryStore, pass_id: str, by_notice: str) -> str | None:
    """대기 중 요청서를 무효로 하고, 그 요청서들의 사건 ID를 돌려준다 (lock 안에서 호출)."""
    superseded = None
    for d in store.drafts.values():
        if store.cases[d.case_id].pass_id == pass_id and d.status == DraftStatus.PENDING_APPROVAL:
            d.status = DraftStatus.INVALIDATED
            superseded = d.case_id
            store.record(
                RecordKind.INVALIDATED, f"{d.draft_id}: 새 공지({by_notice})로 무효", d.case_id
            )
    return superseded


async def run(
    store: InMemoryStore, case_id: str, notice_id: str, pass_id: str, delay: float
) -> None:
    async def step(s: ProgressStep, detail: str = "") -> None:
        with store.lock:
            if store.closed:
                raise SessionClosed
            store.emit(case_id, s, detail)
        if delay:
            await asyncio.sleep(delay)

    def finish(decision: Decision, reasons: list[ReasonCode], summary: str, **extra) -> Case:
        case = Case(
            case_id=case_id,
            pass_id=pass_id,
            notice_id=notice_id,
            decision=decision,
            reasons=reasons,
            summary=summary,
            created_at=now(),
            **extra,
        )
        with store.lock:
            store.cases[case_id] = case
            store.record(RecordKind.DECIDED, f"{decision}: {summary}", case_id)
            store.runs[case_id] = ("done", "")
            store.emit(case_id, S.CASE_DONE, decision.value)
        return case

    newer = (ReasonCode.NEWER_NOTICE_EXISTS, "더 최근 공지가 있어 그 공지 기준으로 판단해요")

    try:
        await step(S.EVENT_RECEIVED)
        with store.lock:
            p, n = store.passes[pass_id], store.notices[notice_id]
            h = snapshot.notice_hash(n)
            store.record(RecordKind.NOTICE_RECEIVED, f"공지 {notice_id} 받음", case_id)
            # 사전 차단 (AI 호출 없이)
            branch = _branch_match(p, n)
            if branch is BranchMatch.OTHER:
                pre = (ReasonCode.OTHER_BRANCH, "내 지점 공지가 아니에요")
            elif (pass_id, h) in store.seen_hashes:
                pre = (ReasonCode.DUPLICATE_NOTICE, "같은 공지를 다시 받았어요")
            elif p.is_settled():
                pre = (ReasonCode.ALREADY_RESOLVED, "이미 해결된 이용권이에요")
            elif p.usage.used_sessions is not None and (
                p.usage.used_sessions == p.contract.total_sessions
            ):
                pre = (ReasonCode.NO_REMAINING_SESSIONS, "남은 수업이 없어요")
            else:
                pre = None
                store.seen_hashes[(pass_id, h)] = case_id
        if pre:
            await step(S.PRECHECK_DONE, "사전 확인에서 멈춤")
            finish(Decision.SILENT, [pre[0]], pre[1])
            return
        if branch is BranchMatch.UNCLEAR:
            # 요청서를 만들지 않고, 기존 대기 요청서도 무효화하지 않는다 (리뷰 004 라운드 3)
            await step(S.PRECHECK_DONE, "어느 지점 공지인지 확인 필요")
            finish(
                Decision.HOLD,
                [ReasonCode.BRANCH_UNCLEAR],
                "어느 지점 공지인지 확실하지 않아요",
                checklist=[f"이 공지가 {p.business.branch} 공지인지 확인해 주세요"],
            )
            return
        await step(S.PRECHECK_DONE)

        cls = _classify(n.body)
        superseded: str | None = None
        correction = [ReasonCode.CORRECTION_RECEIVED] if n.corrects_notice_id else []
        if _relevant(n, cls):
            with store.lock:
                if not store.is_latest_relevant(pass_id, notice_id):
                    finish(Decision.SILENT, [newer[0]], newer[1], classification=cls)
                    return
                store.relevant_notice[pass_id] = notice_id
                superseded = _invalidate_pending(store, pass_id, notice_id)
                if superseded is None and n.corrects_notice_id:
                    corrected = store.case_for_notice(pass_id, n.corrects_notice_id)
                    superseded = corrected.case_id if corrected else None
        common = {"classification": cls, "supersedes_case_id": superseded}

        if cls.notice_type == NoticeType.SUSPENSION:
            reasons = [ReasonCode.SHORT_SUSPENSION_NO_IMPACT, *correction]
            msg = "짧은 휴업이라 남은 횟수에 영향이 없어요"
            finish(Decision.SILENT, reasons, msg, **common)
            return
        if cls.notice_type == NoticeType.OTHER:
            reasons = [ReasonCode.NOT_RELEVANT, *correction]
            finish(Decision.SILENT, reasons, "돈이 걸린 변화가 아니에요", **common)
            return
        if cls.notice_type == NoticeType.RUMOR:
            finish(
                Decision.HOLD,
                [ReasonCode.MISSING_NOTICE_SOURCE],
                "공지 원문이 없어 확인이 더 필요해요",
                checklist=["센터의 공식 공지 원문(캡처)을 받아 주세요"],
                **common,
            )
            return

        await step(S.CONTRACT_READ)
        if missing := p.missing_amount_inputs():
            finish(
                Decision.HOLD,
                [ReasonCode.MISSING_CONTRACT_INFO],
                "계약서에서 회차나 금액을 확인하지 못했어요",
                checklist=[f"확인 필요: {m}" for m in missing],
                **common,
            )
            return

        await step(S.RULES_SEARCH, "임시 파이프라인: 근거 검색 없음")
        money = summarize(p)
        plan = plan_routes(p)
        routes = list(plan.routes)
        if cls.notice_type == NoticeType.TRANSFER:
            routes.append(Route.SUCCESSOR)
        await step(S.VERIFY_DONE)

        biz = f"{p.business.name} {p.business.branch or ''}".strip()
        fill = {
            "biz": biz,
            "remaining": money.remaining_sessions,
            "unused": _won(money.unused_value),
            "principal": _won(money.remaining_installment_principal),
        }
        with store.lock:
            # 저장 직전 재확인: 그사이 더 새 관련 공지가 처리됐으면 옛 공지로 요청서를 만들지 않는다
            if store.relevant_notice.get(pass_id) != notice_id:
                finish(Decision.SILENT, [newer[0]], newer[1], **common)
                return
            snap = snapshot.take(store, pass_id, notice_id)
            draft_ids = []
            for r in routes:
                title, text = DRAFT_TEXT[r]
                d = Draft(
                    draft_id=new_id("draft"),
                    case_id=case_id,
                    route=r,
                    title=title,
                    body=text.format(**fill),
                    evidence=[EvidenceItem(label="운영 종료 공지", source_ref=notice_id)],
                    missing_info=[MISSING_CITATIONS],
                    snapshot=snap,
                    created_at=now(),
                )
                store.drafts[d.draft_id] = d
                draft_ids.append(d.draft_id)
                store.record(RecordKind.DRAFT_READY, f"{d.draft_id} ({r}) 준비", case_id)
            # 사건을 drafts와 같은 lock 구간에서 저장 (승인이 사건 없는 요청서를 보지 않게)
            case = Case(
                case_id=case_id,
                pass_id=pass_id,
                notice_id=notice_id,
                decision=Decision.ACTION,
                reasons=[ReasonCode.CLOSURE_WITH_REMAINING, *correction],
                summary=f"{biz} 운영 종료, 요청서 {len(draft_ids)}건 준비",
                created_at=now(),
                money=money,
                routes=routes,
                excluded_routes=plan.excluded,
                checklist=plan.checklist,
                draft_ids=draft_ids,
                **common,
            )
            store.cases[case_id] = case
            store.record(RecordKind.DECIDED, f"ACTION: {case.summary}", case_id)
        await step(S.DRAFT_READY, f"요청서 {len(draft_ids)}건")
        with store.lock:
            store.runs[case_id] = ("done", "")
            store.emit(case_id, S.CASE_DONE, Decision.ACTION.value)
    except SessionClosed:  # 세션이 지워짐. 볼 사람이 없으니 그냥 멈춘다
        log.info("세션 종료로 처리 중단: %s", case_id)
    except Exception:  # 화면이 멈추지 않게 오류도 이벤트로 알린다
        with store.lock:
            store.runs[case_id] = ("error", "처리 중 문제가 생겼어요")
            store.emit(case_id, S.CASE_ERROR, "처리 중 문제가 생겼어요. 다시 시도해 주세요")
        log.exception("파이프라인 실패: %s", case_id)
