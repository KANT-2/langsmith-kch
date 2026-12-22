"""승인 · 거절 · 본문 수정. 모든 판단은 lock 안에서 (연속 클릭 S06).

- 승인: 같은 이용권의 공지가 처리 중이면 409 busy (끝난 뒤 다시). 근거가 비었거나, 인용을 원문과
  다시 대조해(verifier, 오늘 기준) 통과하지 못하면 409 incomplete
  (allow_incomplete=True면 허용: 가짜 파이프라인으로 화면 만들 때만). 스냅샷을 다시 만들어 비교
  → 다르면 무효(S03). 같으면 모의 발송함 1건 (실제 발송 없음)
- 승인 유효기간 24시간 (EXEC-04, PM 확정): 최종 검증 시점(요청서 버전 created_at)부터 24시간.
  서버 판정은 UTC, 화면 표시는 KST. 지나면 409 approval_expired (자동 승인·자동 발송 없음,
  세션 유효기간과 별개). 복구(POST /api/drafts/{id}/reverify)는 최신 계약·금액·근거·목표·사건
  버전을 다시 검증하고 새 요청서 버전(새 승인 토큰)을 만든다. 이전 토큰은 다시 승인되지 않는다
- 이미 모의 발송된 요청서를 다시 승인하면 같은 결과를 돌려준다 (두 번 눌러도 1건)
- 거절: 발송 0건 (S07)
- 본문 수정: 대기 중일 때만. 문구 검사를 통과하면 새 요청서, 옛 것은 superseded.
  빈칸(missing_info)은 본문 수정으로 풀리지 않는다
- 빈칸 채우기: 필수 빈칸만, 항목별 값을 형식 검사한 뒤 새 요청서 (app/approval/info.py)
- 승인 때 빈칸을 다시 나누고 채운 값도 다시 검사한다. 선택 빈칸은 승인을 막지 않는다
"""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.passes.cooldown import record_case_reject_decline
from app.schemas import (
    Case,
    Citation,
    Draft,
    DraftOrigin,
    DraftStatus,
    NoticeType,
    OutboxItem,
    ProvidedInfo,
    RecordKind,
)
from app.verify.citations import CONTRACT_SOURCE_PREFIX, ContractCorpus, validate_citations
from app.verify.wording import find_banned_words

from . import snapshot
from .body_check import edited_body_issues, money_issues
from .info import InfoKind, check_value, classify_info, split_missing
from .store import InMemoryStore, KeepWrites, new_id, now

MAX_BODY = 5000
KST = ZoneInfo("Asia/Seoul")

# 시험·평가 실행기용 승인 시계 (UTC aware). None이면 실제 UTC 시각
_clock: Callable[[], datetime] | None = None


def set_approval_clock(clock: Callable[[], datetime] | None) -> None:
    """승인 유효기간 판정 시계를 바꿔 끼운다 (평가 실행기 advance_approval_clock)."""
    global _clock
    _clock = clock


def now_utc() -> datetime:
    """서버 판정 시각. 승인 유효기간은 UTC 기준으로 본다 (화면 표시는 KST)."""
    return _clock().astimezone(UTC) if _clock is not None else datetime.now(UTC)


def approval_ttl() -> timedelta:
    return timedelta(seconds=int(get_settings().approval_ttl_s))


def approval_expires_at(d: Draft) -> datetime:
    """최종 검증 시점(요청서 버전 created_at) + 24시간. UTC aware."""
    return d.created_at.astimezone(UTC) + approval_ttl()


def approval_expired(d: Draft, at: datetime | None = None) -> bool:
    return (at or now_utc()) >= approval_expires_at(d)


def _utc_iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _expired_error(d: Draft) -> "DraftError":
    at = now_utc()
    expires = approval_expires_at(d)
    return DraftError(
        "approval_expired",
        d,
        expires_at=_utc_iso(expires),
        server_time_utc=_utc_iso(at),
        ttl_seconds=int(approval_ttl().total_seconds()),
        recover_url=f"/api/drafts/{d.draft_id}/reverify",
    )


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


class StaleDraft(DraftError, KeepWrites):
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
    # 인용은 자기 경로 것만 (리뷰 011 #33: 다른 경로 요청서의 인용으로 바꾸면 승인되던 문제)
    issues += [
        f"{c.citation_id}: 다른 요청 경로의 인용"
        for c in public
        if not c.citation_id.startswith(f"{d.route.value}/")
    ]
    case = _case(store, d)
    kind = case.classification.notice_type if case.classification else None
    if kind in (NoticeType.TRANSFER, NoticeType.SUSPENSION) and not contract:
        issues.append("계약서 조항 인용이 없어요")  # 승계·휴업 요청서는 내 계약서가 근거
    if contract:
        p = store.get_pass(_case(store, d).pass_id)
        if p is None:
            issues.append("계약서를 찾지 못해 인용을 대조할 수 없어요")
        else:
            corpus = ContractCorpus.from_pass(p)
            check = validate_citations(contract, as_of=_today_kst(), corpus=corpus)
            issues += [f"{cid}: {why.value}" for cid, why in check.rejected]
    if not public:
        if kind == NoticeType.CLOSURE:
            issues.append("필수 근거 없음: 법·약관 조항")  # 운영 종료는 계약서만으로 승인 안 됨
        return issues
    if verifier is None:  # 대조할 수 없으면 통과로 치지 않는다
        return [*issues, "인용을 원문과 대조할 수 없어요"]
    p = store.get_pass(case.pass_id)
    required = getattr(verifier, "required_issues", None)
    if kind == NoticeType.CLOSURE and p is not None and required is not None:
        issues += required(d.route, p, public)  # 경로별 필수 조항 (리뷰 011 #42)
    try:
        return [*issues, *verifier.verify(public)]
    except Exception as e:
        return [*issues, f"인용 검증 실행 실패: {type(e).__name__}"]


def _provided_issue(label: str, value: str) -> str | None:
    if classify_info(label) == InfoKind.EVIDENCE:
        return "근거는 입력으로 채울 수 없어요"
    return check_value(label, value)


def fill_info(store: InMemoryStore, draft_id: str, items: list[tuple[str, str]]) -> Draft:
    """필수 빈칸에 값을 넣는다. 모두 검사를 통과하면 새 요청서 버전, 옛 것은 superseded.

    - 승인을 막는 빈칸(missing_info) 중 필수만 채울 수 있다. 근거 부족은 채울 수 없다
    - 선택 빈칸은 값을 받지 않는다 (없어도 보낼 수 있음)
    - 하나라도 틀리면 아무것도 바꾸지 않고 422 invalid_info (errors에 항목별 사유)
    """
    with store.lock:
        d = _get(store, draft_id)
        if d.status in (DraftStatus.MOCK_SENT, DraftStatus.REJECTED):
            raise DraftError("not_editable", d)
        if store.running_for_pass(_case(store, d).pass_id):
            raise DraftError("busy", d, retry_after_s=2)
        _check_fresh(store, d)
        errors: list[dict[str, str]] = []
        seen: set[str] = set()
        if not items:
            errors.append({"label": "", "reason": "채울 빈칸이 없어요"})
        for label, value in items:
            if label in seen:
                why = "같은 빈칸이 두 번 있어요"
            elif label in d.optional_info:
                why = "선택 빈칸이라 없어도 보낼 수 있어요"
            elif label not in d.missing_info:
                why = "이 요청서에 없는 빈칸이에요"
            elif classify_info(label) == InfoKind.EVIDENCE:
                why = "근거는 입력으로 채울 수 없어요"
            elif classify_info(label) == InfoKind.OPTIONAL:
                why = "선택 빈칸이라 없어도 보낼 수 있어요"
            else:
                why = check_value(label, value)
            seen.add(label)
            if why:
                errors.append({"label": label, "reason": why})
        if errors:
            raise DraftError("invalid_info", d, errors=errors)

        filled = [ProvidedInfo(label=label, value=value.strip()) for label, value in items]
        done = {p.label for p in filled}
        new = d.model_copy(
            update={
                "draft_id": new_id("draft"),
                "missing_info": [x for x in d.missing_info if x not in done],
                "provided_info": [
                    *(p for p in d.provided_info if p.label not in done),
                    *filled,
                ],
                "status": DraftStatus.PENDING_APPROVAL,
                "origin": DraftOrigin.USER_EDIT,
                "supersedes_draft_id": d.draft_id,
                "verified_context": snapshot.verification_context(store, _case(store, d)),
                "created_at": now(),
            },
            deep=True,
        )
        _replace(store, d, new, f"빈칸 {len(filled)}개 입력")
        return new


def _replace(store: InMemoryStore, old: Draft, new: Draft, what: str) -> None:
    old.status = DraftStatus.SUPERSEDED
    store.save_draft(old)
    store.save_draft(new)
    case = _case(store, old)
    case.draft_ids = [new.draft_id if x == old.draft_id else x for x in case.draft_ids]
    store.save_case(case)
    store.record(RecordKind.EDITED, f"{old.draft_id} → {new.draft_id} {what}", old.case_id)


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
        if d.status in (DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED):
            raise _stale(store, d)
        if store.running_for_pass(_case(store, d).pass_id):
            raise DraftError("busy", d, retry_after_s=2)
        # 승인 유효기간 24시간: 지나면 자동 승인·자동 발송 없이 409 approval_expired
        if approval_expired(d):
            raise _expired_error(d)
        _check_fresh(store, d)
        if not allow_incomplete:
            issues = _citation_issues(store, d, verifier)
            # 빈칸을 다시 나누고(저장된 분류를 믿지 않음), 채운 값도 다시 검사한다
            blocking, _ = split_missing(d.missing_info)
            info_issues = [
                f"{p.label}: {why}"
                for p in d.provided_info
                if (why := _provided_issue(p.label, p.value))
            ]
            # 고친 본문은 원래 본문의 검증된 금액·사실을 그대로 담아야 한다 (UI-08)
            info_issues += edited_body_issues(store, d)
            if issues or blocking or info_issues:
                raise DraftError(
                    "incomplete",
                    d,
                    missing_info=blocking,
                    citation_issues=issues,
                    info_issues=info_issues,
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


def _context_changes(before, after) -> list[str]:
    changes: list[str] = []
    if before.goal != after.goal or before.goal_confirmed_at != after.goal_confirmed_at:
        changes.append("확인된 목표가 바뀜")
    if before.preference_version != after.preference_version and not changes:
        changes.append("이용권 선호가 바뀜")
    if before.case_hash != after.case_hash:
        changes.append("사건 판단 내용이 바뀜")
    return changes


def reverify(
    store: InMemoryStore,
    draft_id: str,
    allow_incomplete: bool = False,
    verifier: CitationVerifier | None = None,
) -> Draft:
    """승인 만료(24시간) 뒤 복구: 최신 상태를 다시 검증하고 새 승인 버전을 만든다 (EXEC-04).

    - 계약·금액·사건 버전: snapshot을 다시 만들어 비교 (다르면 무효 → 409 stale)
    - 목표·사건 내용: 마지막 검증 때의 verified_context와 지금 값 비교 (다르면 409 stale)
    - 근거·필수 빈칸·채운 값·고친 본문·금액: approve와 같은 규칙으로 다시 검사
      (실패 → 409 incomplete)
    - 통과하면 새 draft_id(새 승인 토큰)와 새 created_at(새 24시간)을 가진 요청서 버전을 만들고,
      이전 요청서는 superseded로 둔다. 자동 승인·자동 발송은 하지 않는다
    """
    with store.lock:
        d = _get(store, draft_id)
        if d.status == DraftStatus.MOCK_SENT:
            raise DraftError("already_sent", d)
        if d.status == DraftStatus.REJECTED:
            raise DraftError("rejected", d)
        if d.status in (DraftStatus.INVALIDATED, DraftStatus.SUPERSEDED):
            raise _stale(store, d)
        if store.running_for_pass(_case(store, d).pass_id):
            raise DraftError("busy", d, retry_after_s=2)
        at = now_utc()
        expires = approval_expires_at(d)
        if at < expires:
            raise DraftError(
                "approval_not_expired",
                d,
                expires_at=_utc_iso(expires),
                server_time_utc=_utc_iso(at),
                ttl_seconds=int(approval_ttl().total_seconds()),
            )
        _check_fresh(store, d)
        case = _case(store, d)
        context = snapshot.verification_context(store, case)
        if d.verified_context is not None and d.verified_context != context:
            changes = _context_changes(d.verified_context, context)
            d.status = DraftStatus.INVALIDATED
            store.save_draft(d)
            store.record(
                RecordKind.INVALIDATED,
                f"{d.draft_id}: 복구 재검증에서 맥락이 바뀜 ({', '.join(changes)})",
                d.case_id,
            )
            raise DraftError(
                "stale", d, new_case_id=None, new_draft_id=None, reverify_issues=changes
            )
        if not allow_incomplete:
            issues = _citation_issues(store, d, verifier)
            blocking, _ = split_missing(d.missing_info)
            info_issues = [
                f"{p.label}: {why}"
                for p in d.provided_info
                if (why := _provided_issue(p.label, p.value))
            ]
            info_issues += edited_body_issues(store, d)
            info_issues += money_issues(store, d)
            if issues or blocking or info_issues:
                raise DraftError(
                    "incomplete",
                    d,
                    missing_info=blocking,
                    citation_issues=issues,
                    info_issues=info_issues,
                )
        fresh = snapshot.take(store, case.pass_id, case.notice_id)
        new = d.model_copy(
            update={
                "draft_id": new_id("draft"),
                "status": DraftStatus.PENDING_APPROVAL,
                "origin": DraftOrigin.WRITER,
                "supersedes_draft_id": d.draft_id,
                "snapshot": fresh,
                "verified_context": context,
                "created_at": at.astimezone(KST),
            },
            deep=True,
        )
        _replace(store, d, new, "승인 만료 뒤 재검증 새 버전")
        return new


def reject(store: InMemoryStore, draft_id: str, at: datetime | None = None) -> Draft:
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
        # 거절한 추천 7일 쿨다운: 같은 이용권·같은 조건(공지 종류)은 7일 동안 다시 권하지 않는다
        record_case_reject_decline(store, _case(store, d), d.route, at=at or now())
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
                "verified_context": snapshot.verification_context(store, _case(store, d)),
                "created_at": now(),
            },
            deep=True,
        )
        _replace(store, d, new, "본문 수정")
        return new
