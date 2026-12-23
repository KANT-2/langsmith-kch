"""기본 예제 데이터: 민지의 1년치 가상 이야기 (data/demo/story.json).

새 세션마다 이용권·이용 기록·지난 폐업과 환불·빌려준 돈·기억을 채운다. 실제 사람·업체가 아니다.

- 과거 사건도 서비스 코드로 만든다. 규칙 분류·규칙 문장만 써서 유료 호출과 추적 전송이 없다
- 한 번 만든 이야기를 프로세스마다 갖고 있다가 세션에 복사한다. ID가 늘 같아서 로그인으로
  게스트 데이터를 합쳐도 두 번 쌓이지 않는다
- 과거 시각은 이야기를 만드는 스레드에서만 보인다 (store.story_clock)
- 이야기를 만들지 못하면 이용권만 넣고 세션은 그대로 연다
"""

import asyncio
import copy
import heapq
import json
import logging
import threading
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from app.approval.store import InMemoryStore, StoryClock, now, story_clock

log = logging.getLogger(__name__)
_LOCK = threading.Lock()
_CACHE: dict[Path, InMemoryStore] = {}
_FIELDS = (
    "passes",
    "notices",
    "cases",
    "drafts",
    "records",
    "outbox",
    "runs",
    "notice_seq",
    "relevant_notice",
    "run_pass",
    "seen_hashes",
    "docs",
)
# 촬영용 선택 (scripts/run_video_demo.py만 바꾼다)
skip_main = False
main_goal: str | None = "want_to_end"


def fill(store, folder: Path) -> None:
    """새 세션 저장소에 예제 데이터를 넣는다. story.json이 없는 폴더면 이용권만."""
    if (folder / "story.json").is_file():
        try:
            store.import_story(_copy(_template(folder)))
            return
        except Exception:
            log.exception("예제 이야기를 채우지 못해 이용권만 넣습니다")
    store.load_passes(folder)


def _copy(src: InMemoryStore) -> InMemoryStore:
    """세션끼리 같은 객체를 나눠 갖지 않게 통째로 복사한다."""
    out = InMemoryStore()
    for name in _FIELDS:
        setattr(out, name, copy.deepcopy(getattr(src, name)))
    return out


def _template(folder: Path) -> InMemoryStore:
    with _LOCK:
        if folder not in _CACHE:
            # 로그인처럼 이벤트 루프 안에서 불려도 되도록 새 스레드에서 만든다
            with ThreadPoolExecutor(max_workers=1) as pool:
                _CACHE[folder] = pool.submit(build, folder).result()
        return _CACHE[folder]


def _set_at(when: str) -> datetime:
    clock = story_clock.get()
    assert clock is not None
    clock.at = datetime.fromisoformat(when)
    return clock.at


def _expect(result):
    """API 함수가 오류 응답을 돌려주면 조용히 넘기지 않는다."""
    if getattr(result, "status_code", 200) >= 400:
        raise RuntimeError(result.body.decode("utf-8"))
    return result


def _play(stories: Iterable[Iterator[str]]) -> None:
    """여러 이야기를 시간순으로 섞어 실행한다. 각 이야기는 다음 일이 생길 시각을 yield한다."""
    queue: list[tuple[datetime, int, str, Iterator[str]]] = []

    def push(n: int, steps: Iterator[str]) -> None:
        when = next(steps, None)
        if when is not None:
            heapq.heappush(queue, (datetime.fromisoformat(when), n, when, steps))

    for n, steps in enumerate(stories):
        push(n, steps)
    while queue:
        _, n, when, steps = heapq.heappop(queue)
        _set_at(when)
        push(n, steps)


def _past_closure(store, item: dict, evidence) -> Iterator[str]:
    from app.api import refunds
    from app.approval import service as approval
    from app.graph import notice_graph
    from app.graph.drafting import rule_writer
    from app.passes import refund_check
    from app.schemas import Notice, NoticeChannel, SourceTrust
    from app.schemas.refund import RefundCheckReply
    from app.tasks import lifecycle

    yield item["notice_at"]
    at = now()
    p = store.get_pass(item["pass_id"])
    notice = Notice(
        notice_id=f"notice-{item['pass_id']}",
        business_id=p.business.business_id,
        channel=NoticeChannel.GROUP_CHAT,
        received_at=at,
        body=item["body"],
        source_trust=SourceTrust.OFFICIAL,
    )
    with store.lock:
        case_id = store.accept_notice(notice, p.pass_id)
    asyncio.run(
        notice_graph.run(
            store, case_id, notice.notice_id, p.pass_id, 0, writer=rule_writer, evidence=evidence
        )
    )
    case = store.get_case(case_id)
    if case is None or not case.draft_ids:
        raise RuntimeError(f"과거 사건을 만들지 못했어요: {item['pass_id']}")
    goal, _ = lifecycle.create_goal(store, case_id, now=at)
    searcher = evidence.searcher()

    def advance(when: datetime) -> None:
        lifecycle.advance(store, goal["goal_id"], now=when, searcher=searcher)

    advance(at)
    yield item["approved_at"]
    at = now()
    for draft in store.drafts_of(store.get_case(case_id)):
        approval.approve(store, draft.draft_id, allow_incomplete=True)
    _expect(
        refunds.put_refund_plan(
            case_id, refunds.RefundPlanIn(expected_refund_on=item["refund_on"]), store
        )
    )
    advance(at)
    for reply in item["replies"]:
        yield reply["at"]
        at = now()
        with store.lock:
            refund_check.run_refund_checks(store, as_of=at, now_fn=lambda at=at: at)
        body = refunds.RefundCheckIn(
            response=RefundCheckReply(reply["response"]), received_amount=reply["amount"], at=at
        )
        _expect(refunds.respond_refund_check(case_id, body, store))
        advance(at)
    if item.get("next_refund_on"):
        _expect(
            refunds.put_refund_plan(
                case_id, refunds.RefundPlanIn(expected_refund_on=item["next_refund_on"]), store
            )
        )
        advance(at)


def _loan(store, item: dict) -> Iterator[str]:
    from app.loans import service as loans
    from app.p0b.preferences_ext import set_relation

    yield item["at"]
    keys = ("role", "counterparty_ref", "principal", "due_on", "interest_kind", "interest_basis")
    req = {k: item.get(k) for k in keys}
    loan_id = loans.create_loan(
        store, {**req, "annual_rate_pct": item.get("annual_rate_pct"), "funded": True}
    )["loan"]["loan_id"]
    set_relation(store, loan_id, item["relation"])
    if item.get("reminder"):
        extra = {"goal": item["goal"]} if item.get("goal") else {}
        loans.set_preference(store, loan_id, item["reminder"], item.get("tone"), **extra)
    for r in item["repayments"]:
        yield f"{r['on']}T20:00:00+09:00"
        loans.add_repayment(store, loan_id, r)
    if item.get("completed_at"):
        yield item["completed_at"]
        for actor in ("counterparty", "owner"):
            snap = loans.view(store, loans.get_loan(store, loan_id))["repayment_snapshot"]
            loans.confirm(
                store,
                loan_id,
                {
                    "actor_role": actor,
                    "target_version": snap["version"],
                    "target_hash": snap["hash"],
                },
            )


def build(folder: Path) -> InMemoryStore:
    """이야기를 처음부터 만든다. 호출한 스레드의 시각·ID만 바뀐다."""
    from langsmith import tracing_context

    from app.config import get_settings
    from app.graph.evidence import EvidenceFinder
    from app.p0b import prevention
    from app.personal import service as personal

    story = json.loads((folder / "story.json").read_text(encoding="utf-8"))
    evidence = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)
    store, everything = InMemoryStore(), InMemoryStore()
    everything.load_passes(folder)
    main_id = story["main_pass_id"]
    passes = {
        p.pass_id: p for p in everything.list_passes() if not (skip_main and p.pass_id == main_id)
    }
    for p in passes.values():
        store.save_pass(p)
    token = story_clock.set(StoryClock(now()))
    try:
        with tracing_context(enabled=False):
            for pass_id, days in story["usage_dates"].items():
                if pass_id not in passes:
                    continue
                for n, day in enumerate(days, 1):
                    on = _set_at(f"{day}T21:00:00+09:00").date()
                    prevention.log_usage(store, pass_id, n, on, via="demo_story")
            _set_at("2026-01-12T20:00:00+09:00")
            personal.patch_profile(store, story["profile"])
            for m in story["memories"]:
                pid = m.get("pass_id")
                # 주인공 이용권의 목표 기억은 고른 목표와 어긋나지 않을 때만 넣는다
                if (pid and pid not in passes) or (pid == main_id and main_goal != "want_to_end"):
                    continue
                _set_at(m["at"])
                personal.create_memory(store, {k: v for k, v in m.items() if k != "at"})
            for pass_id, goal in story["pass_goals"].items():
                goal = main_goal if pass_id == main_id else goal
                if pass_id in passes and goal:
                    signed = passes[pass_id].contract.signed_on
                    _set_at(f"{signed}T21:00:00+09:00")
                    personal.set_pass_preference(store, pass_id, {"goal": goal})
            _play(
                [
                    *(_past_closure(store, x, evidence) for x in story["past_closures"]),
                    *(_loan(store, x) for x in story["loans"]),
                ]
            )
    finally:
        story_clock.reset(token)
    return store
