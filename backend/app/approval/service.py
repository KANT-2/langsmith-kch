"""승인 · 거절 · 본문 수정. 모든 판단은 lock 안에서 (연속 클릭 S06).

- 승인: 같은 이용권의 공지가 처리 중이면 409 busy (끝난 뒤 다시). 근거가 비었거나, 인용을 원문과
  다시 대조해(verifier, 오늘 기준) 통과하지 못하면 409 incomplete
  (allow_incomplete=True면 허용: 가짜 파이프라인으로 화면 만들 때만). 스냅샷을 다시 만들어 비교
  → 다르면 무효(S03). 같으면 모의 발송함 1건 (실제 발송 없음)
- 이미 모의 발송된 요청서를 다시 승인하면 같은 결과를 돌려준다 (두 번 눌러도 1건)
- 거절: 발송 0건 (S07)
- 본문 수정: 대기 중일 때만. 문구 검사를 통과하면 새 요청서, 옛 것은 superseded
"""

from collections.abc import Iterable
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from app.schemas import Case, Citation, Draft, DraftOrigin, DraftStatus, OutboxItem, RecordKind
from app.verify.citations import CONTRACT_SOURCE_PREFIX, ContractCorpus, validate_citations
from app.verify.wording import find_banned_words

from . import snapshot
from .store import InMemoryStore, new_id, now

MAX_BODY = 5000
KST = ZoneInfo("Asia/Seoul")


def _today_kst() -> date:
    return datetime.now(KST).date()


class CitationVerifier(Protocol):
    """인용 원문 대조 (app/graph/evidence.py EvidenceFinder). 문제 목록, 비면 통과."""

    def verify(self, citations: Iterable[Citation]) -> list[str]: ...


class DraftError(Exception):
    """API가 409/422로 바꿔 돌려주는 오류."""

    def __init__(self, code: str, draft: Draft, **extra: object) -> None:
        super().__init__(code)
        self.code, self.draft, self.extra = code, draft, extra


class StaleDraft(DraftError):
    pass


def _get(store: InMemoryStore, draft_id: str) -> Draft:
    d = store.get_draft(draft_id)
    if d is None:
        raise KeyError(draft_id)
    return d


def _case(store: InMemoryStore, d: Draft) -> Case:
    case = store.get_case(d.case_id)
    assert case is not None, d.case_id  # 요청서는 사건과 같은 lock 구간에서 저장된다
    return case


def _stale(store: InMemoryStore, d: Draft) -> StaleDraft:
    nxt_case = store.successor_case(d.case_id)
    nxt_draft = store.successor_draft(d.draft_id)
    return StaleDraft(
        "stale",
        d,
        new_case_id=nxt_case.case_id if nxt_case else None,
        new_draft_id=nxt_draft.draft_id if nxt_draft else None,
    )


def _check_fresh(store: InMemoryStore, d: Draft) -> None:
    """대기 중 요청서가 아직 최신인지. 아니면 무효로 바꾸고 StaleDraft."""
    if d.status in (DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED):
        raise _stale(store, d)
    case = _case(store, d)
    current = snapshot.take(store, case.pass_id, case.notice_id)
    if current != d.snapshot:
        d.status = DraftStatus.INVALIDATED
        store.save_draft(d)
        store.record(
            RecordKind.INVALIDATED, f"{d.draft_id}: 승인 직전 확인에서 내용이 바뀜", d.case_id
        )
        raise _stale(store, d)


def _citation_issues(
    store: InMemoryStore, d: Draft, verifier: CitationVerifier | None
) -> list[str]:
    """계약서 인용은 저장소의 계약서와, 나머지(법·약관)는 verifier로 원문과 대조한다."""
    if not d.citations:
        return ["근거 인용이 없어요"]
    contract = [c for c in d.citations if c.source_id.startswith(CONTRACT_SOURCE_PREFIX)]
    public = [c for c in d.citations if not c.source_id.startswith(CONTRACT_SOURCE_PREFIX)]
    issues: list[str] = []
    if contract:
        p = store.get_pass(_case(store, d).pass_id)
        if p is None:
            issues.append("계약서를 찾지 못해 인용을 대조할 수 없어요")
        else:
            corpus = ContractCorpus.from_pass(p)
            check = validate_citations(contract, as_of=_today_kst(), corpus=corpus)
            issues += [f"{cid}: {why.value}" for cid, why in check.rejected]
    if not public:
        return issues
    if verifier is None:  # 대조할 수 없으면 통과로 치지 않는다
        return [*issues, "인용을 원문과 대조할 수 없어요"]
    try:
        return [*issues, *verifier.verify(public)]
    except Exception as e:
        return [*issues, f"인용 검증 실행 실패: {type(e).__name__}"]


def approve(
    store: InMemoryStore,
    draft_id: str,
    allow_incomplete: bool = False,
    verifier: CitationVerifier | None = None,
) -> Draft:
    with store.lock:
        d = _get(store, draft_id)
        if d.status == DraftStatus.MOCK_SENT:
            return d
        if d.status == DraftStatus.REJECTED:
            raise DraftError("rejected", d)
        if store.running_for_pass(_case(store, d).pass_id):
            raise DraftError("busy", d, retry_after_s=2)
        _check_fresh(store, d)
        if not allow_incomplete:
            issues = _citation_issues(store, d, verifier)
            if issues or d.missing_info:
                raise DraftError(
                    "incomplete", d, missing_info=d.missing_info, citation_issues=issues
                )
        d.status = DraftStatus.APPROVED
        store.record(RecordKind.APPROVED, f"{d.draft_id} 승인", d.case_id)
        store.add_outbox(
            OutboxItem(outbox_id=new_id("out"), draft_id=d.draft_id, route=d.route, saved_at=now())
        )
        d.status = DraftStatus.MOCK_SENT
        store.save_draft(d)
        store.record(RecordKind.MOCK_SENT, f"{d.draft_id} 모의 발송함에 저장", d.case_id)
        return d


def reject(store: InMemoryStore, draft_id: str) -> Draft:
    with store.lock:
        d = _get(store, draft_id)
        if d.status == DraftStatus.REJECTED:
            return d
        if d.status == DraftStatus.MOCK_SENT:
            raise DraftError("already_sent", d)
        if d.status in (DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED):
            raise _stale(store, d)
        d.status = DraftStatus.REJECTED
        store.save_draft(d)
        store.record(RecordKind.REJECTED, f"{d.draft_id} 거절", d.case_id)
        return d


def edit(store: InMemoryStore, draft_id: str, body: str) -> Draft:
    with store.lock:
        d = _get(store, draft_id)
        if d.status in (DraftStatus.MOCK_SENT, DraftStatus.REJECTED):
            raise DraftError("not_editable", d)
        if store.running_for_pass(_case(store, d).pass_id):
            raise DraftError("busy", d, retry_after_s=2)
        _check_fresh(store, d)
        body = body.strip()
        if not body or len(body) > MAX_BODY:
            raise DraftError("invalid_body", d, max_length=MAX_BODY)
        if banned := find_banned_words(body):
            raise DraftError("banned_words", d, words=banned)

        new = d.model_copy(
            update={
                "draft_id": new_id("draft"),
                "body": body,
                "status": DraftStatus.PENDING_APPROVAL,
                "origin": DraftOrigin.USER_EDIT,
                "supersedes_draft_id": d.draft_id,
                "created_at": now(),
            },
            deep=True,
        )
        d.status = DraftStatus.SUPERSEDED
        store.save_draft(d)
        store.save_draft(new)
        case = _case(store, d)
        case.draft_ids = [new.draft_id if x == d.draft_id else x for x in case.draft_ids]
        store.save_case(case)
        store.record(RecordKind.EDITED, f"{d.draft_id} → {new.draft_id} 본문 수정", d.case_id)
        return new
