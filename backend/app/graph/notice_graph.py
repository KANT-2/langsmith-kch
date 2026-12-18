"""공지 판단 그래프 (LangGraph) — S01 흐름. 12/17 가짜 파이프라인을 대체.

노드: 사전 확인 → 분류(LLM, 키 없으면 규칙) → 기준 공지 갱신 → 종류별 분기 → 계약 확인
      → 근거 검색(데이터 파트 연결 전) → 검증·요청서 → 끝
각 노드가 판정을 내리면 state["done"]으로 바로 끝난다. 판정 자체는 코드 규칙이다
(모델은 공지 종류만 읽는다). LangSmith 추적이 켜져 있으면 그래프·분류 호출이 Run으로 남는다.

정정·순서 규칙 (S03, 리뷰 004):
- "관련 공지" = 종료·승계 공지, 또는 정정 공지(corrects_notice_id)
  휴업·기타·소문은 관련 공지가 아니다
- 관련 공지만 이용권의 기준 공지(relevant_notice_of)를 바꾸고, 그때 대기 중 요청서를 무효로 한다
- 기준 공지는 접수 순서(seq)로만 앞으로 간다. 늦게 끝난 옛 공지가 새 공지를 덮지 않는다
- 요청서를 저장하기 직전에 내 공지가 아직 기준 공지인지 다시 본다. 아니면 요청서를 만들지 않는다
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.approval import snapshot
from app.approval.store import InMemoryStore, SessionClosed, new_id, now
from app.schemas import (
    Case,
    Decision,
    Draft,
    DraftStatus,
    Notice,
    NoticeClassification,
    NoticeType,
    Pass,
    ProgressStep,
    ReasonCode,
    RecordKind,
    RequestWriterInput,
    Route,
)
from app.verify.money import summarize
from app.verify.routes import plan_routes

from .classify import ClassifiedBy, Classifier, negated, rule_classifier
from .evidence import MISSING_EVIDENCE, EvidenceFinder, RouteEvidence
from .writer import DraftWriter, template_writer, write

S = ProgressStep
CLASSIFIED_BY_TEXT = {
    ClassifiedBy.AI: "AI",
    ClassifiedBy.RULES: "규칙 (AI 키 없음)",
    ClassifiedBy.RULES_FALLBACK: "규칙 (AI 분류 실패)",
}
log = logging.getLogger(__name__)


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


def _branch_mentions(business_name: str, body: str) -> set[str]:
    """본문에서 'OO점'(+조사) 모양의 낱말을 띄어쓰기 단위로 뽑는다. 흔한 일반 낱말은 뺀다.

    업체명이 앞에 붙은 낱말(A필라테스강남점)은 업체명을 떼고 본다. 지점 이름은 낱말 전체가
    같아야 같은 지점이다 — '신연남점'은 '연남점'이 아니다 (12/17 팀 리뷰 반례).
    """
    name, found = _norm(business_name), set()
    for tok in body.split():
        tok = tok.strip(_PUNCT)
        if name and tok.startswith(name):
            tok = tok[len(name) :]
        m = _BRANCH_WORD.match(tok)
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
    if _branch_mentions(p.business.name, n.body) - {_norm(mine)}:
        # 내 지점 말고 다른 지점 같은 낱말이 하나라도 있으면 확인 질문. 내 지점이 함께 적혀
        # 있어도 마찬가지 — "강남점 종료, 연남점 정상 운영"을 글자로는 가려낼 수 없다 (12/17)
        return BranchMatch.UNCLEAR
    return BranchMatch.MINE  # 내 지점만 적혀 있거나 지점 언급 없음


def _relevant(n: Notice, cls: NoticeClassification) -> bool:
    return n.corrects_notice_id is not None or cls.notice_type in (
        NoticeType.CLOSURE,
        NoticeType.TRANSFER,
    )


def _pass(store: InMemoryStore, pass_id: str) -> Pass:
    p = store.get_pass(pass_id)
    assert p is not None, pass_id  # 공지 접수 때 이용권을 확인한다 (api/notices.py)
    return p


def _notice(store: InMemoryStore, notice_id: str) -> Notice:
    n = store.get_notice(notice_id)
    assert n is not None, notice_id  # accept_notice로 저장된 뒤에 그래프가 돈다
    return n


def _invalidate_pending(store: InMemoryStore, pass_id: str, by_notice: str) -> str | None:
    """대기 중 요청서를 무효로 하고, 그 요청서들의 사건 ID를 돌려준다 (lock 안에서 호출)."""
    superseded = None
    for d in store.pending_drafts_for_pass(pass_id):
        d.status = DraftStatus.INVALIDATED
        store.save_draft(d)
        superseded = d.case_id
        store.record(
            RecordKind.INVALIDATED, f"{d.draft_id}: 새 공지({by_notice})로 무효", d.case_id
        )
    return superseded


@dataclass
class Deps:
    store: InMemoryStore
    delay: float
    classifier: Classifier
    writer: DraftWriter = template_writer
    evidence: EvidenceFinder | None = None  # 없으면 근거 검색 없이 (요청서는 승인 불가로 남음)


class State(TypedDict, total=False):
    case_id: str
    notice_id: str
    pass_id: str
    unclear: bool  # 본문에 다른 지점 같은 낱말 → HOLD
    cls: NoticeClassification
    correction: list[ReasonCode]
    superseded: str | None
    evidence: RouteEvidence  # 경로마다 검증을 통과한 인용 (근거 검색을 했을 때만)
    done: bool  # 판정이 나서 끝


NEWER = (ReasonCode.NEWER_NOTICE_EXISTS, "더 최근 공지가 있어 그 공지 기준으로 판단해요")


def _deps(config: RunnableConfig) -> Deps:
    return config["configurable"]["deps"]


async def _step(d: Deps, case_id: str, s: ProgressStep, detail: str = "") -> None:
    with d.store.lock:
        if d.store.closed:
            raise SessionClosed
        d.store.emit(case_id, s, detail)
    if d.delay:
        await asyncio.sleep(d.delay)


def _finish(
    d: Deps, st: State, decision: Decision, reasons: list[ReasonCode], summary: str, **extra
) -> State:
    case = Case(
        case_id=st["case_id"],
        pass_id=st["pass_id"],
        notice_id=st["notice_id"],
        decision=decision,
        reasons=reasons,
        summary=summary,
        created_at=now(),
        **extra,
    )
    with d.store.lock:
        d.store.save_case(case)
        d.store.record(RecordKind.DECIDED, f"{decision}: {summary}", case.case_id)
        d.store.set_run(case.case_id, "done")
        d.store.emit(case.case_id, S.CASE_DONE, decision.value)
    return {"done": True}


def _common(st: State) -> dict[str, Any]:
    return {"classification": st["cls"], "supersedes_case_id": st.get("superseded")}


async def precheck(st: State, config: RunnableConfig) -> State:
    """AI 호출 없이 거르는 단계: 다른 지점, 같은 공지, 해결된 이용권, 다 쓴 이용권."""
    d, case_id, pass_id = _deps(config), st["case_id"], st["pass_id"]
    await _step(d, case_id, S.EVENT_RECEIVED)
    store = d.store
    with store.lock:
        p, n = _pass(store, pass_id), _notice(store, st["notice_id"])
        h = snapshot.notice_hash(n)
        store.record(RecordKind.NOTICE_RECEIVED, f"공지 {n.notice_id} 받음", case_id)
        branch = _branch_match(p, n)
        if branch is BranchMatch.OTHER:
            pre = (ReasonCode.OTHER_BRANCH, "내 지점 공지가 아니에요")
        elif store.seen_case(pass_id, h) is not None:
            pre = (ReasonCode.DUPLICATE_NOTICE, "같은 공지를 다시 받았어요")
        elif p.is_settled():
            pre = (ReasonCode.ALREADY_RESOLVED, "이미 해결된 이용권이에요")
        elif p.usage.used_sessions is not None and (
            p.usage.used_sessions == p.contract.total_sessions
        ):
            pre = (ReasonCode.NO_REMAINING_SESSIONS, "남은 수업이 없어요")
        else:
            pre = None
            store.mark_seen(pass_id, h, case_id)
    if pre:
        await _step(d, case_id, S.PRECHECK_DONE, "사전 확인에서 멈춤")
        return _finish(d, st, Decision.SILENT, [pre[0]], pre[1])
    if branch is BranchMatch.UNCLEAR:
        # 요청서를 만들지 않고, 기존 대기 요청서도 무효화하지 않는다 (리뷰 004 라운드 3)
        await _step(d, case_id, S.PRECHECK_DONE, "어느 지점 공지인지 확인 필요")
        return _finish(
            d,
            st,
            Decision.HOLD,
            [ReasonCode.BRANCH_UNCLEAR],
            "어느 지점 공지인지 확실하지 않아요",
            checklist=[f"이 공지가 {p.business.branch} 공지인지 확인해 주세요"],
        )
    await _step(d, case_id, S.PRECHECK_DONE)
    return {}


async def classify(st: State, config: RunnableConfig) -> State:
    """공지 종류 읽기. 모델은 분류만 하고 판정은 하지 않는다."""
    d = _deps(config)
    with d.store.lock:
        body = _notice(d.store, st["notice_id"]).body
    cls, by = await d.classifier(body)
    with d.store.lock:
        if d.store.closed:
            raise SessionClosed
        d.store.record(
            RecordKind.NOTICE_RECEIVED,
            f"공지 분류: {cls.notice_type} ({CLASSIFIED_BY_TEXT[by]})",
            st["case_id"],
        )
    if cls.notice_type in (NoticeType.CLOSURE, NoticeType.TRANSFER) and negated(
        body, cls.notice_type
    ):
        # 종료·승계로 읽혔지만 '폐업하지 않습니다'·'정상 운영' 같은 말이 있음 → 확인 질문.
        # 기준 공지를 바꾸지 않으므로 기존 대기 요청서도 그대로 둔다 (리뷰 010)
        return _finish(
            d,
            {**st, "cls": cls},
            Decision.HOLD,
            [ReasonCode.CLASSIFICATION_UNCERTAIN],
            "운영 종료·승계 공지인지 확실하지 않아요",
            checklist=[
                "공지에 '하지 않습니다'·'정상 운영' 같은 말이 있어요. 실제 내용을 확인해 주세요"
            ],
            classification=cls,
        )
    return {"cls": cls}


async def order(st: State, config: RunnableConfig) -> State:
    """관련 공지면 기준 공지를 갱신하고 대기 요청서를 무효로 한다 (S03)."""
    d, pass_id, notice_id = _deps(config), st["pass_id"], st["notice_id"]
    store, cls = d.store, st["cls"]
    n = _notice(store, notice_id)
    superseded: str | None = None
    correction = [ReasonCode.CORRECTION_RECEIVED] if n.corrects_notice_id else []
    if _relevant(n, cls):
        with store.lock:
            if not store.is_latest_relevant(pass_id, notice_id):
                return _finish(d, st, Decision.SILENT, [NEWER[0]], NEWER[1], classification=cls)
            store.set_relevant_notice(pass_id, notice_id)
            superseded = _invalidate_pending(store, pass_id, notice_id)
            if superseded is None and n.corrects_notice_id:
                corrected = store.case_for_notice(pass_id, n.corrects_notice_id)
                superseded = corrected.case_id if corrected else None
    return {"superseded": superseded, "correction": correction}


async def triage(st: State, config: RunnableConfig) -> State:
    """요청서가 필요 없는 종류는 여기서 끝: 휴업(SILENT), 기타(SILENT), 소문(HOLD)."""
    d, t, correction = _deps(config), st["cls"].notice_type, st["correction"]
    if t == NoticeType.SUSPENSION:
        reasons = [ReasonCode.SHORT_SUSPENSION_NO_IMPACT, *correction]
        msg = "짧은 휴업이라 남은 횟수에 영향이 없어요"
        return _finish(d, st, Decision.SILENT, reasons, msg, **_common(st))
    if t == NoticeType.OTHER:
        reasons = [ReasonCode.NOT_RELEVANT, *correction]
        return _finish(d, st, Decision.SILENT, reasons, "돈이 걸린 변화가 아니에요", **_common(st))
    if t == NoticeType.RUMOR:
        return _finish(
            d,
            st,
            Decision.HOLD,
            [ReasonCode.MISSING_NOTICE_SOURCE],
            "공지 원문이 없어 확인이 더 필요해요",
            checklist=["센터의 공식 공지 원문(캡처)을 받아 주세요"],
            **_common(st),
        )
    return {}


async def contract(st: State, config: RunnableConfig) -> State:
    d = _deps(config)
    await _step(d, st["case_id"], S.CONTRACT_READ)
    with d.store.lock:
        missing = _pass(d.store, st["pass_id"]).missing_amount_inputs()
    if missing:
        return _finish(
            d,
            st,
            Decision.HOLD,
            [ReasonCode.MISSING_CONTRACT_INFO],
            "계약서에서 회차나 금액을 확인하지 못했어요",
            checklist=[f"확인 필요: {m}" for m in missing],
            **_common(st),
        )
    return {}


def _routes(p: Pass, cls: NoticeClassification):
    plan = plan_routes(p)
    routes = list(plan.routes)
    if cls.notice_type == NoticeType.TRANSFER:
        routes.append(Route.SUCCESSOR)
    return plan, routes


async def rules_search(st: State, config: RunnableConfig) -> State:
    """경로마다 근거 조항을 찾고 인용 검증을 통과한 것만 남긴다 (app/graph/evidence.py).

    어느 경로에도 근거가 없으면 요청서 없이 HOLD. 일부 경로만 없으면 그 요청서는
    missing_info가 남아 승인되지 않는다.
    """
    d, case_id = _deps(config), st["case_id"]
    if d.evidence is None:
        await _step(d, case_id, S.RULES_SEARCH, "근거 검색 없음")
        return {}
    with d.store.lock:
        p = _pass(d.store, st["pass_id"])
    _, routes = _routes(p, st["cls"])
    ev = await asyncio.to_thread(d.evidence.find, routes)
    found = len(ev.all())
    with d.store.lock:
        note = "; ".join(ev.notes[:3])
        msg = f"근거 조항 {found}건 확인" + (f" ({note})" if note else "")
        d.store.record(RecordKind.DECIDED, msg, case_id)
    await _step(d, case_id, S.RULES_SEARCH, f"근거 조항 {found}건 확인")
    if routes and not found:
        return _finish(
            d,
            st,
            Decision.HOLD,
            [ReasonCode.CITATION_NOT_VERIFIED],
            "근거 조항을 원문에서 확인하지 못했어요",
            checklist=["요청서에 붙일 법·약관 조항을 확인하지 못했어요. 원문을 확인해 주세요"],
            money=summarize(p),
            **_common(st),
        )
    return {"evidence": ev}


async def draft(st: State, config: RunnableConfig) -> State:
    """금액·경로는 코드로 계산하고(app/verify), 경로마다 요청서를 만든다."""
    d, case_id, pass_id, notice_id = _deps(config), st["case_id"], st["pass_id"], st["notice_id"]
    store, cls, common = d.store, st["cls"], _common(st)
    with store.lock:
        p = _pass(store, pass_id)
    money = summarize(p)
    plan, routes = _routes(p, cls)
    ev = st.get("evidence")
    await _step(d, case_id, S.VERIFY_DONE)

    biz = f"{p.business.name} {p.business.branch or ''}".strip()
    reasons = [ReasonCode.CLOSURE_WITH_REMAINING, *st["correction"]]
    summary = f"{biz} 운영 종료, 요청서 {len(routes)}건 준비"
    planned = Case(
        case_id=case_id,
        pass_id=pass_id,
        notice_id=notice_id,
        decision=Decision.ACTION,
        reasons=reasons,
        summary=summary,
        created_at=now(),
        money=money,
        routes=routes,
        excluded_routes=plan.excluded,
        checklist=plan.checklist,
        **common,
    )
    inp = RequestWriterInput(
        case=planned,
        pass_record=p,
        routes=routes,
        excluded_routes=plan.excluded,
        checklist=plan.checklist,
        citations=ev.all() if ev else [],
    )
    # 작성기(검사·재작성 포함)는 lock 밖에서. 실패하면 요청서 없이 HOLD → 승인·발송 불가 (S01-V06)
    res = await write(d.writer, inp)
    if not res.ok or res.output is None:
        # 재확인과 저장을 한 lock 구간에서 (RLock이라 _finish가 다시 잡아도 됨). 그사이 정정이
        # 처리돼 옛 사건이 HOLD로 남는 경합을 막는다 (리뷰 010 재리뷰 2)
        with store.lock:
            if store.relevant_notice_of(pass_id) != notice_id:
                return _finish(d, st, Decision.SILENT, [NEWER[0]], NEWER[1], **common)
            issues = "; ".join(res.issues[:3]) or "사유 없음"
            store.record(
                RecordKind.DECIDED, f"요청서 작성 실패 ({res.attempts}회): {issues}", case_id
            )
            return _finish(
                d,
                st,
                Decision.HOLD,
                [ReasonCode.EXECUTION_FAILED],
                "요청서를 자동으로 완성하지 못했어요",
                checklist=["요청서 검사를 통과하지 못했어요. 내용을 확인한 뒤 다시 시도해 주세요"],
                money=money,
                **common,
            )
    with store.lock:
        # 저장 직전 재확인: 그사이 더 새 관련 공지가 처리됐으면 옛 공지로 요청서를 만들지 않는다
        if store.relevant_notice_of(pass_id) != notice_id:
            return _finish(d, st, Decision.SILENT, [NEWER[0]], NEWER[1], **common)
        snap = snapshot.take(store, pass_id, notice_id)
        draft_ids = []
        for w in res.output.drafts:
            missing = list(w.missing_info)
            if ev is not None and not w.citation_ids and MISSING_EVIDENCE not in missing:
                missing.append(MISSING_EVIDENCE)  # 근거 없는 요청서는 승인되지 않게 (서버 규칙)
            dr = Draft(
                draft_id=new_id("draft"),
                case_id=case_id,
                route=w.route,
                title=w.title,
                body=w.body,
                citations=[c for c in inp.citations if c.citation_id in w.citation_ids],
                evidence=w.evidence,
                missing_info=missing,
                snapshot=snap,
                created_at=now(),
            )
            store.save_draft(dr)
            draft_ids.append(dr.draft_id)
            store.record(RecordKind.DRAFT_READY, f"{dr.draft_id} ({w.route}) 준비", case_id)
        # 사건을 drafts와 같은 lock 구간에서 저장 (승인이 사건 없는 요청서를 보지 않게)
        case = planned.model_copy(update={"draft_ids": draft_ids, "created_at": now()})
        store.save_case(case)
        store.record(RecordKind.DECIDED, f"ACTION: {case.summary}", case_id)
    await _step(d, case_id, S.DRAFT_READY, f"요청서 {len(draft_ids)}건")
    with store.lock:
        store.set_run(case_id, "done")
        store.emit(case_id, S.CASE_DONE, Decision.ACTION.value)
    return {"done": True}


ORDER = ["precheck", "classify", "order", "triage", "contract", "rules_search", "draft"]
NODES = {
    "precheck": precheck,
    "classify": classify,
    "order": order,
    "triage": triage,
    "contract": contract,
    "rules_search": rules_search,
    "draft": draft,
}


def build_graph():
    """판정이 나면(done) 바로 END, 아니면 다음 노드로."""
    g = StateGraph(State)
    for name in ORDER:
        g.add_node(name, NODES[name])
    g.add_edge(START, ORDER[0])
    for cur, nxt in zip(ORDER, ORDER[1:], strict=False):
        g.add_conditional_edges(cur, lambda st, nxt=nxt: END if st.get("done") else nxt, [nxt, END])
    g.add_edge(ORDER[-1], END)
    return g.compile()


GRAPH = build_graph()


async def run(
    store: InMemoryStore,
    case_id: str,
    notice_id: str,
    pass_id: str,
    delay: float,
    classifier: Classifier | None = None,
    writer: DraftWriter | None = None,
    evidence: EvidenceFinder | None = None,
) -> None:
    deps = Deps(store, delay, classifier or rule_classifier, writer or template_writer, evidence)
    try:
        await GRAPH.ainvoke(
            {"case_id": case_id, "notice_id": notice_id, "pass_id": pass_id},
            config={
                "configurable": {"deps": deps},
                "run_name": "notice_graph",
                "tags": ["notice", "S01"],
                "metadata": {"case_id": case_id, "pass_id": pass_id},
            },
        )
    except SessionClosed:  # 세션이 지워짐. 볼 사람이 없으니 그냥 멈춘다
        log.info("세션 종료로 처리 중단: %s", case_id)
    except Exception:  # 화면이 멈추지 않게 오류도 이벤트로 알린다
        with store.lock:
            store.set_run(case_id, "error", "처리 중 문제가 생겼어요")
            store.emit(case_id, S.CASE_ERROR, "처리 중 문제가 생겼어요. 다시 시도해 주세요")
        log.exception("그래프 실패: %s", case_id)
