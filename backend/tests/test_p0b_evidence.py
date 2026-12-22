"""P0-B N08 근거 유효기간 만료 감지 · 정기 재검증 잡."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.approval.store import InMemoryStore
from app.p0b import evidence_revalidation as evr
from app.scheduler import tick
from app.schemas import (
    Case,
    Citation,
    Decision,
    Draft,
    ReasonCode,
    Route,
    VersionSnapshot,
)
from app.verify.citations import RowsCorpus

KST = ZoneInfo("Asia/Seoul")
QUOTE = "사업자는 운영을 종료하는 경우 남은 이용료를 14일 이내에 환급한다."
AS_OF = date(2026, 12, 22)


def _corpus(*, version="1", effective_from="2026-01-01", effective_until=None, repealed=False):
    rows = [
        {
            "id": "a1",
            "text": QUOTE,
            "document_id": "sample_terms",
            "article": "제8조 제1항",
            "version": version,
            "effective_from": effective_from,
            "effective_until": effective_until,
            "repealed": repealed,
        }
    ]
    c = RowsCorpus.from_rows(rows)
    assert c.errors == []
    return c


def _store_with_cited_draft() -> InMemoryStore:
    store = InMemoryStore()
    case = Case(
        case_id="case-1",
        pass_id="pass-1",
        notice_id="notice-1",
        decision=Decision.ACTION,
        reasons=[ReasonCode.CLOSURE_WITH_REMAINING],
        summary="환급을 요청해요",
        draft_ids=["draft-1"],
        created_at=datetime(2026, 12, 20, 9, tzinfo=KST),
    )
    draft = Draft(
        draft_id="draft-1",
        case_id="case-1",
        route=Route.BUSINESS,
        title="환급 요청서",
        body="남은 이용료를 환급해 주세요.",
        citations=[
            Citation(
                citation_id="c1",
                source_id="sample_terms",
                article="제8조 제1항",
                quote=QUOTE,
            )
        ],
        snapshot=VersionSnapshot(
            notice_hash="h1", latest_notice_id="notice-1", contract_version=1, pass_hash="p1"
        ),
        created_at=datetime(2026, 12, 20, 9, tzinfo=KST),
    )
    store.cases[case.case_id] = case
    store.drafts[draft.draft_id] = draft
    return store


def test_register_reference_rejects_unverified_quote_and_is_idempotent():
    store = InMemoryStore()
    corpus = _corpus()
    with pytest.raises(evr.EvidenceError) as e:
        evr.register_reference(
            store,
            source_id="sample_terms",
            article="제8조 제1항",
            quote="원문에 없는 문장입니다",
            corpus=corpus,
            as_of=AS_OF,
        )
    assert e.value.status == 422 and e.value.code == "citation_not_verified"
    assert evr.list_refs(store) == []

    first = evr.register_reference(
        store,
        source_id="sample_terms",
        article="제8조 제1항",
        quote=QUOTE,
        used_in={"kind": "manual", "id": "t1"},
        corpus=corpus,
        as_of=AS_OF,
    )
    assert first["created"] is True
    again = evr.register_reference(
        store,
        source_id="sample_terms",
        article="제8조 제1항",
        quote=QUOTE,
        used_in={"kind": "manual", "id": "t1"},
        corpus=corpus,
        as_of=AS_OF,
    )
    assert again["created"] is False and len(evr.list_refs(store)) == 1


def test_revalidation_job_is_periodic_and_idempotent():
    store = InMemoryStore()
    corpus = _corpus()
    evr.register_reference(
        store,
        source_id="sample_terms",
        article="제8조 제1항",
        quote=QUOTE,
        corpus=corpus,
        as_of=AS_OF,
    )
    first = evr.revalidation_tick(store, as_of=datetime(2026, 12, 22, 9, tzinfo=KST), corpus=corpus)
    assert first["ran"] is True and first["due"] is True
    assert first["scanned"] == 1 and first["new_findings"] == 0
    assert first["next_due_on"] == "2026-12-29"
    ref = evr.list_refs(store)[0]
    assert ref["last_status"] == "valid" and ref["last_checked_on"] == "2026-12-22"

    # 같은 날 두 번째 호출은 주기 전이라 건너뛴다
    second = evr.revalidation_tick(
        store, as_of=datetime(2026, 12, 22, 15, tzinfo=KST), corpus=corpus
    )
    assert second["ran"] is False and second["due"] is False
    # 7일 뒤에는 다시 돈다
    later = evr.revalidation_tick(store, as_of=datetime(2026, 12, 29, 9, tzinfo=KST), corpus=corpus)
    assert later["ran"] is True and later["new_findings"] == 0
    # 강제 실행도 중복 기록을 만들지 않는다
    forced = evr.revalidation_tick(
        store, as_of=datetime(2026, 12, 29, 10, tzinfo=KST), corpus=corpus, force=True
    )
    assert forced["ran"] is True and forced["new_findings"] == 0
    assert evr.list_findings(store) == []


def test_expired_effective_until_is_detected_without_changing_draft_or_decision():
    store = _store_with_cited_draft()
    valid = _corpus()
    added = evr.sync_from_store(store, corpus=valid, as_of=AS_OF)
    assert added == 1 and len(evr.list_refs(store)) == 1
    before = store.get_draft("draft-1").model_dump(mode="json")

    expired = _corpus(effective_until="2026-12-01")
    out = evr.revalidation_tick(
        store,
        as_of=datetime(2026, 12, 22, 9, tzinfo=KST),
        corpus=expired,
        force=True,
        interval_days=7,
    )
    assert out["ran"] is True and out["new_findings"] == 1
    finding = out["findings"][0]
    assert finding["status"] == "expired"
    assert finding["effective_until"] == "2026-12-01"
    assert finding["requires_review"] is True and finding["auto_applied"] is False
    assert finding["used_in"] == {"kind": "draft", "id": "draft-1", "case_id": "case-1"}

    findings = evr.list_findings(store)
    assert len(findings) == 1 and findings[0]["finding_id"].startswith("evr-")
    ref = evr.list_refs(store)[0]
    assert ref["last_status"] == "expired"

    # 자동 변경 금지: 요청서·판단은 그대로
    after = store.get_draft("draft-1").model_dump(mode="json")
    assert after == before
    assert store.get_case("case-1").decision is Decision.ACTION

    # 알림 1건 (같은 finding은 다시 만들지 않음)
    notes = [b for _, _, b in store.list_docs("notification")]
    evidence_notes = [n for n in notes if n.get("code") == "EVIDENCE_REVALIDATION"]
    assert len(evidence_notes) == 1
    assert evidence_notes[0]["target"]["ref_id"] == ref["ref_id"]
    assert evidence_notes[0]["meta"]["auto_applied"] is False

    again = evr.revalidation_tick(
        store, as_of=datetime(2026, 12, 22, 12, tzinfo=KST), corpus=expired, force=True
    )
    assert again["new_findings"] == 0 and len(evr.list_findings(store)) == 1
    assert (
        len(
            [
                b
                for _, _, b in store.list_docs("notification")
                if b.get("code") == "EVIDENCE_REVALIDATION"
            ]
        )
        == 1
    )


def test_version_change_and_repeal_are_detected():
    store = InMemoryStore()
    v1 = _corpus(version="1")
    evr.register_reference(
        store, source_id="sample_terms", article="제8조 제1항", quote=QUOTE, corpus=v1, as_of=AS_OF
    )
    v2 = _corpus(version="2")
    out = evr.revalidation_tick(
        store, as_of=datetime(2026, 12, 22, 9, tzinfo=KST), corpus=v2, force=True
    )
    assert out["new_findings"] == 1 and out["findings"][0]["status"] == "version_changed"
    assert out["findings"][0]["detail"]["was"]["version"] == "1"
    assert out["findings"][0]["detail"]["now"]["version"] == "2"

    store2 = InMemoryStore()
    evr.register_reference(
        store2, source_id="sample_terms", article="제8조 제1항", quote=QUOTE, corpus=v1, as_of=AS_OF
    )
    repealed = _corpus(version="1", repealed=True)
    out2 = evr.revalidation_tick(
        store2, as_of=datetime(2026, 12, 22, 9, tzinfo=KST), corpus=repealed, force=True
    )
    assert out2["findings"][0]["status"] == "repealed"


def test_empty_store_has_no_invented_findings_and_status_is_empty():
    store = InMemoryStore()
    st = evr.revalidation_status(store, as_of=AS_OF)
    assert st["refs"] == 0 and st["findings"] == 0 and st["due"] is True
    out = evr.revalidation_tick(
        store, as_of=datetime(2026, 12, 22, 9, tzinfo=KST), corpus=_corpus()
    )
    assert out["ran"] is True and out["scanned"] == 0 and out["new_findings"] == 0


def test_scheduler_tick_runs_evidence_revalidation_and_reports_it():
    store = _store_with_cited_draft()
    # 실데이터 코퍼스에는 이 가상 출처가 없으므로 직접 등록 코퍼스로 대신한다
    evr.register_reference(
        store,
        source_id="sample_terms",
        article="제8조 제1항",
        quote=QUOTE,
        corpus=_corpus(),
        as_of=AS_OF,
    )
    rep = tick.tick_store(store, as_of=datetime(2026, 12, 22, 9, tzinfo=KST))
    assert "evidence_revalidation_ran" in rep and "evidence_revalidations_new" in rep
    assert rep["evidence_revalidation_ran"] is True
    rep2 = tick.tick_store(store, as_of=datetime(2026, 12, 22, 10, tzinfo=KST))
    assert rep2["evidence_revalidation_ran"] is False


def test_evidence_api_register_and_status_with_real_corpus(client):
    quote = (
        "금전대차에 관한 계약상의 최고이자율은 연 25퍼센트를 초과하지 아니하는 "
        "범위 안에서 대통령령으로 정한다."
    )
    body = {"source_id": "interest_limit_act", "article": "제2조 제1항", "quote": quote}
    r = client.post("/api/evidence/references", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["created"] is True and r.json()["source_id"] == "interest_limit_act"

    bad = client.post(
        "/api/evidence/references",
        json={
            "source_id": "interest_limit_act",
            "article": "제2조 제1항",
            "quote": "없는 문장입니다",
        },
    )
    assert bad.status_code == 422 and bad.json()["error"] == "citation_not_verified"

    status = client.get("/api/evidence/status").json()
    assert status["refs"] == 1 and status["findings"] == 0
    assert status["auto_applied"] is False and status["due"] is True

    run = client.post(
        "/api/evidence/revalidate",
        json={"as_of": "2026-12-22T09:00:00+09:00", "force": True},
    )
    assert run.status_code == 200, run.text
    assert run.json()["ran"] is True and run.json()["scanned"] == 1
    assert run.json()["new_findings"] == 0 and run.json()["auto_applied"] is False
    assert client.get("/api/evidence/revalidations").json()["total"] == 0
