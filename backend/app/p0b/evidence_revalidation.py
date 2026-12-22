"""N08 근거 유효기간 및 정기 재검증 (만료 감지 · 잡 인터페이스).

- 인용(Citation)이 실제로 쓰일 때 그 근거의 판본·시행일·효력 종료일을 evidence_ref 로 남긴다.
- 재검증 잡(revalidation_tick)이 주기(기본 7일)마다 돌면서:
  효력 종료(expired)·폐지(repealed)·판본 변경(version_changed)·원문 불일치(quote_changed)를 찾아
  evidence_revalidation 문서와 알림(ntf-evidence-…)을 만든다.
- 자동으로 판단·요청서·사건을 바꾸지 않는다 (auto_applied=False, requires_review=True).
  근거가 바뀌면 사람이 다시 검토한다.
- 표본이 없으면 아무것도 지어내지 않는다 (refs=0 → findings=0).
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from typing import Any

from app.approval.store import KST
from app.approval.store import now as _now
from app.schemas import Citation
from app.verify.citations import FileCorpus, default_sources_dir, validate_citations

REF = "evidence_ref"
FINDING = "evidence_revalidation"
STATE = "evidence_revalidation_state"
RUN = "evidence_revalidation_run"
DEFAULT_INTERVAL_DAYS = 7


class EvidenceError(Exception):
    def __init__(self, status: int, code: str, detail: str, extra: dict | None = None) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail
        self.extra = extra or {}


def _as_date(value: datetime | date | None) -> date:
    if value is None:
        return _now().astimezone(KST).date()
    if isinstance(value, datetime):
        return value.astimezone(KST).date() if value.tzinfo else value.date()
    return value


def _as_datetime(value: datetime | None) -> datetime:
    if value is None:
        return _now()
    return value if value.tzinfo else value.replace(tzinfo=KST)


def default_corpus() -> FileCorpus:
    return FileCorpus(default_sources_dir())


def ref_id_for(source_id: str, article: str, quote: str, used_in: dict | None = None) -> str:
    key = "|".join(
        [
            source_id.strip(),
            article.strip(),
            hashlib.sha256(" ".join(quote.split()).encode("utf-8")).hexdigest()[:16],
            f"{(used_in or {}).get('kind', '')}:{(used_in or {}).get('id', '')}",
        ]
    )
    return "ev-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def list_refs(store) -> list[dict[str, Any]]:
    return [body for _id, _v, body in store.list_docs(REF)]


def list_findings(store) -> list[dict[str, Any]]:
    rows = [body for _id, _v, body in store.list_docs(FINDING)]
    return sorted(rows, key=lambda r: (r.get("checked_on", ""), r.get("ref_id", "")))


def _new_ref(c: Citation, corpus, as_of: date, used_in: dict | None) -> dict[str, Any] | None:
    src = corpus.get_source(c.source_id)
    if src is None:
        return None
    rid = ref_id_for(c.source_id, c.article, c.quote, used_in)
    return {
        "ref_id": rid,
        "source_id": c.source_id,
        "article": c.article,
        "quote": c.quote,
        "source_version": c.source_version,
        "observed_version": src.version,
        "observed_effective_from": src.effective_from.isoformat() if src.effective_from else None,
        "observed_effective_until": src.effective_until.isoformat()
        if src.effective_until
        else None,
        "observed_repealed": src.repealed,
        "registered_as_of": as_of.isoformat(),
        "first_seen_at": _now().isoformat(),
        "last_checked_on": None,
        "last_status": "registered",
        "used_in": used_in or {"kind": "manual", "id": None},
        "auto_applied": False,
    }


def _save_ref(store, ref: dict[str, Any]) -> bool:
    with store.lock:
        if store.get_doc(REF, ref["ref_id"]) is not None:
            return False
        store.put_doc(REF, ref["ref_id"], ref, expected_version=0)
    return True


def sync_from_store(store, corpus=None, as_of: date | None = None) -> int:
    """저장된 요청서들의 인용을 evidence_ref 로 등록한다. 새로 등록한 수를 돌려준다."""
    corpus = corpus or default_corpus()
    day = _as_date(as_of)
    added = 0
    for case in store.list_cases():
        for draft in store.drafts_of(case):
            for c in draft.citations:
                ref = _new_ref(
                    c, corpus, day, {"kind": "draft", "id": draft.draft_id, "case_id": case.case_id}
                )
                if ref is not None and _save_ref(store, ref):
                    added += 1
    return added


def register_reference(
    store,
    *,
    source_id: str,
    article: str,
    quote: str,
    source_version: str | None = None,
    used_in: dict | None = None,
    corpus=None,
    as_of: date | datetime | None = None,
) -> dict[str, Any]:
    """이미 검증된 인용 하나를 명시적으로 등록한다 (원문에 없으면 422)."""
    corpus = corpus or default_corpus()
    day = _as_date(as_of)
    cit = Citation(
        citation_id="reg",
        source_id=source_id,
        article=article,
        quote=quote,
        source_version=source_version,
    )
    check = validate_citations([cit], as_of=day, corpus=corpus)
    if check.rejected:
        reason = check.rejected[0][1]
        raise EvidenceError(
            422,
            "citation_not_verified",
            "근거를 원문에서 확인하지 못해 등록하지 않았어요",
            {"reason": str(getattr(reason, "value", reason))},
        )
    ref = _new_ref(cit, corpus, day, used_in)
    if ref is None:  # pragma: no cover - validate가 먼저 막는다
        raise EvidenceError(422, "source_not_found", "근거 문서를 찾지 못했어요")
    if _save_ref(store, ref):
        ref["created"] = True
    else:
        hit = store.get_doc(REF, ref["ref_id"])
        ref = hit[1] if hit else ref
        ref["created"] = False
    return ref


def _status_message(ref: dict[str, Any], status: str, src, as_of: date) -> str:
    used = ref.get("used_in") or {}
    where = f"{used.get('kind', '')}:{used.get('id') or '-'}"
    if status == "expired":
        return (
            f"'{ref['source_id']}' {ref['article']} 근거가 {src.effective_until.isoformat()}부터 "
            f"효력이 없어요. 이 근거를 쓴 곳({where})을 다시 확인해 주세요"
        )
    if status == "version_changed":
        return (
            f"'{ref['source_id']}' {ref['article']} 근거의 판본이 바뀌었어요"
            f"({ref.get('observed_version') or ref.get('observed_effective_from')} → "
            f"{src.version or (src.effective_from.isoformat() if src.effective_from else '?')}). "
            f"이 근거를 쓴 곳({where})을 다시 확인해 주세요"
        )
    if status == "repealed":
        return (
            f"'{ref['source_id']}' {ref['article']} 근거가 폐지됐어요. "
            f"쓴 곳({where})을 다시 확인해 주세요"
        )
    if status == "quote_changed":
        return f"'{ref['source_id']}' {ref['article']} 원문에서 인용 문장이 더 이상 일치하지 않아요"
    if status == "source_missing":
        return f"'{ref['source_id']}' 근거 문서를 더 이상 찾지 못했어요"
    if status == "not_yet_effective":
        return f"'{ref['source_id']}' {ref['article']} 근거가 기준일 기준 아직 시행 전이에요"
    return f"'{ref['source_id']}' {ref['article']} 근거를 다시 확인해 주세요"


def check_reference(ref: dict[str, Any], corpus, as_of: date) -> tuple[str, dict[str, Any] | None]:
    """(현재 상태, 문제면 finding 세부) — 순수 함수. 저장소를 바꾸지 않는다."""
    src = corpus.get_source(ref["source_id"])
    base = {
        "ref_id": ref["ref_id"],
        "source_id": ref["source_id"],
        "article": ref["article"],
        "used_in": ref.get("used_in"),
        "requires_review": True,
        "auto_applied": False,
    }
    if src is None:
        return "source_missing", {**base, "detail": None}
    if not src.valid or src.effective_from is None:
        return "source_invalid", {**base, "detail": "source_invalid"}
    if src.repealed:
        return "repealed", {
            **base,
            "detail": src.effective_until.isoformat() if src.effective_until else None,
        }
    if src.effective_until is not None and as_of >= src.effective_until:
        return "expired", {**base, "detail": src.effective_until.isoformat()}
    if as_of < src.effective_from:
        return "not_yet_effective", {**base, "detail": src.effective_from.isoformat()}
    old_version = ref.get("observed_version")
    old_from = ref.get("observed_effective_from")
    if (old_version is not None and src.version != old_version) or (
        old_from is not None and src.effective_from.isoformat() != old_from
    ):
        return "version_changed", {
            **base,
            "detail": {
                "was": {"version": old_version, "effective_from": old_from},
                "now": {"version": src.version, "effective_from": src.effective_from.isoformat()},
            },
        }
    cit = Citation(
        citation_id="chk",
        source_id=ref["source_id"],
        article=ref["article"],
        quote=ref["quote"],
        source_version=None,
    )
    check = validate_citations([cit], as_of=as_of, corpus=corpus)
    if check.rejected:
        reason = check.rejected[0][1]
        return "quote_changed", {**base, "detail": str(getattr(reason, "value", reason))}
    return "valid", None


def interval_days_from(settings: Any) -> int:
    return int(getattr(settings, "evidence_revalidation_interval_days", DEFAULT_INTERVAL_DAYS))


def _state(store) -> dict[str, Any]:
    hit = store.get_doc(STATE, "state")
    return dict(hit[1]) if hit else {}


def revalidation_status(
    store, *, as_of: datetime | date | None = None, interval_days: int | None = None
) -> dict[str, Any]:
    today = _as_date(as_of)
    interval = int(interval_days or interval_days_from(None))
    st = _state(store)
    last = st.get("last_run_on")
    next_due = st.get("next_due_on")
    if last and not next_due:
        next_due = (date.fromisoformat(last) + timedelta(days=interval)).isoformat()
    due = last is None or (date.fromisoformat(last) + timedelta(days=interval)) <= today
    findings = list_findings(store)
    return {
        "as_of": today.isoformat(),
        "refs": len(list_refs(store)),
        "findings": len(findings),
        "open_findings": sum(1 for f in findings if f.get("status") not in ("valid", "resolved")),
        "last_run_on": last,
        "next_due_on": next_due,
        "interval_days": interval,
        "due": due,
        "auto_applied": False,
        "note": "재검증은 알림과 검토 기록만 만들어요. 판단·요청서를 자동으로 바꾸지 않아요",
    }


def revalidation_tick(
    store,
    *,
    as_of: datetime | date | None = None,
    corpus=None,
    force: bool = False,
    interval_days: int | None = None,
    now_fn=None,
) -> dict[str, Any]:
    """정기 재검증 잡. 주기가 되지 않았고 force가 아니면 아무것도 하지 않는다."""
    today = _as_date(as_of)
    interval = int(interval_days or interval_days_from(None))
    st = _state(store)
    last = st.get("last_run_on")
    due = force or last is None or date.fromisoformat(last) + timedelta(days=interval) <= today
    if not due:
        next_due = st.get("next_due_on") or (
            (date.fromisoformat(last) + timedelta(days=interval)).isoformat() if last else None
        )
        return {
            "ran": False,
            "due": False,
            "as_of": today.isoformat(),
            "scanned": 0,
            "new_refs": 0,
            "new_findings": 0,
            "findings": [],
            "next_due_on": next_due,
            "auto_applied": False,
        }
    corpus = corpus or default_corpus()
    new_refs = sync_from_store(store, corpus=corpus, as_of=today)
    refs = list_refs(store)
    new_findings: list[dict[str, Any]] = []
    stamp = _as_datetime(now_fn() if callable(now_fn) else None)
    for ref in refs:
        status, detail = check_reference(ref, corpus, today)
        # 상태 갱신 (판단·요청서는 건드리지 않는다)
        with store.lock:
            hit = store.get_doc(REF, ref["ref_id"])
            if hit is not None:
                updated = {**hit[1], "last_checked_on": today.isoformat(), "last_status": status}
                store.put_doc(REF, ref["ref_id"], updated)
        if detail is None:
            continue
        finding_id = f"evr-{ref['ref_id']}-{status}-{today.isoformat()}"
        body = {
            "finding_id": finding_id,
            "status": status,
            "checked_on": today.isoformat(),
            "checked_at": stamp.isoformat(),
            "effective_until": detail.get("detail")
            if status == "expired" and isinstance(detail.get("detail"), str)
            else None,
            **detail,
        }
        with store.lock:
            if store.get_doc(FINDING, finding_id) is not None:
                continue
            store.put_doc(FINDING, finding_id, body, expected_version=0)
        new_findings.append(body)
        _emit_notification(store, ref, body, stamp)
    next_due = (today + timedelta(days=interval)).isoformat()
    with store.lock:
        store.put_doc(
            STATE,
            "state",
            {
                "last_run_on": today.isoformat(),
                "last_ran_at": stamp.isoformat(),
                "next_due_on": next_due,
                "interval_days": interval,
                "scanned": len(refs),
                "new_refs": new_refs,
                "new_findings": len(new_findings),
            },
        )
        store.put_doc(
            RUN,
            f"run-{today.isoformat()}",
            {
                "run_on": today.isoformat(),
                "ran_at": stamp.isoformat(),
                "scanned": len(refs),
                "new_refs": new_refs,
                "new_findings": len(new_findings),
                "finding_ids": [f["finding_id"] for f in new_findings],
            },
        )
    return {
        "ran": True,
        "due": True,
        "as_of": today.isoformat(),
        "scanned": len(refs),
        "new_refs": new_refs,
        "new_findings": len(new_findings),
        "findings": new_findings,
        "next_due_on": next_due,
        "auto_applied": False,
    }


def _emit_notification(store, ref: dict[str, Any], finding: dict[str, Any], at: datetime) -> None:
    """만료·판본 변경은 사람이 다시 봐야 하므로 알림 1건(중복 ID 방지)."""
    from app.notifications import store as nstore

    status = finding["status"]
    nid = f"ntf-evidence-{ref['ref_id']}-{status}"
    body = finding.get("checked_on", "")
    rec = nstore.NotificationRecord(
        notification_id=nid,
        code="EVIDENCE_REVALIDATION",
        kind="action",
        title="인용한 근거를 다시 확인해 주세요",
        body=(
            f"[{ref['source_id']} {ref['article']}] 상태: {status} — "
            "자동으로 바꾸지 않았어요. 확인해 주세요"
        ),
        target={
            "type": "evidence",
            "ref_id": ref["ref_id"],
            "source_id": ref["source_id"],
            "status": status,
            "used_in": ref.get("used_in"),
        },
        created_at=at,
        meta={"finding_id": finding["finding_id"], "checked_on": body, "auto_applied": False},
    )
    nstore.put_notification(store, rec)


__all__ = [
    "EvidenceError",
    "check_reference",
    "default_corpus",
    "list_findings",
    "list_refs",
    "register_reference",
    "revalidation_status",
    "revalidation_tick",
    "sync_from_store",
]
