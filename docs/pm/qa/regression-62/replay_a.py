"""Opt-in local P01/S01 and S01-V06 replay; never install into a deployed app."""

import hashlib
import json
import os
from pathlib import Path

from app.agents.request_writer import write_requests
from app.graph.reviewed_notice import ReviewedEvidence, SourceEvidence
from app.schemas import Citation, Pass, RequestWriterOutput, Route, WriterDraft
from app.verify.citations import FileCorpus, validate_citations

ROOT = Path(os.environ["REPLAY_ROOT"]).resolve()
DATA = ROOT / "data"
assert not any(
    os.getenv(k) for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LANGSMITH_API_KEY")
)
fixture = json.loads((DATA / "events/s01_closure.json").read_text())
expected_pass = Pass.model_validate_json(
    (DATA / fixture["agreement_fixture"].removeprefix("data/")).read_text()
)
notice_fixture = fixture["sources"]["notices"][0]
correction_data = json.loads((DATA / "events/s03_correction.json").read_text())
correction_fixture = correction_data["sources"]["notices"][1]
canonical = json.dumps(
    notice_fixture, ensure_ascii=False, sort_keys=True, separators=(",", ":")
)
assert (
    fixture["events"][0]["payload_hash"]
    == "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
)
corr_canonical = json.dumps(
    correction_fixture, ensure_ascii=False, sort_keys=True, separators=(",", ":")
)
assert (
    correction_data["events"][1]["payload_hash"]
    == "sha256:" + hashlib.sha256(corr_canonical.encode()).hexdigest()
)
corpus = FileCorpus(DATA / "sources")


def evidence_for_replay(notice, agreement):
    # Pre-reviewed test replay only. No assumption about typing this text in the real app.
    fields = ("business_id", "branch_text", "body", "channel")
    correction = notice.corrects_notice_id is not None
    row = correction_fixture if correction else notice_fixture
    if (
        agreement != expected_pass
        or any(getattr(notice, x) != row[x] for x in fields)
        or notice.received_at.isoformat() != row["received_at"]
    ):
        return ReviewedEvidence()
    clause = next(c for c in agreement.contract.clauses if c.clause_id == "c7")
    contract = Citation(
        citation_id="fixture-a:c7",
        source_id="fixture-a",
        article=clause.clause_id,
        quote=clause.text,
        source_version=str(agreement.contract.version),
    )
    statute = corpus.get_source("installment_act")
    assert statute is not None
    source_rows = [
        a
        for a in statute.articles
        if a.article_id in {"installment_act:art16-p2", "installment_act:art16-p3"}
    ]
    legal = [
        Citation(
            citation_id=a.article_id,
            source_id=statute.source_id,
            article=a.article,
            quote=a.text,
            source_version=statute.version,
        )
        for a in source_rows
    ]
    checked = validate_citations(legal, as_of=notice.received_at.date(), corpus=corpus)
    assert checked.ok and len(checked.passed) == 2
    citations = [
        SourceEvidence(contract, clause.text),
        *(
            SourceEvidence(c, a.text)
            for c, a in zip(checked.passed, source_rows, strict=True)
        ),
    ]
    if correction:
        transfer = next(c for c in agreement.contract.clauses if c.clause_id == "c3")
        citations.append(
            SourceEvidence(
                Citation(
                    citation_id="fixture-a:c3",
                    source_id="fixture-a",
                    article=transfer.clause_id,
                    quote=transfer.text,
                    source_version=str(agreement.contract.version),
                ),
                transfer.text,
            )
        )
    return ReviewedEvidence(citations=tuple(citations), correction_confirmed=correction)


def writer_for_replay(inp):
    # Deterministic replay formatter; the real #15/#23 validator, retry loop and
    # placeholder renderer still run. No paid inference and no legal entitlement claim.
    def format_replay(_messages):
        mapping = {
            Route.BUSINESS: (
                "계약 해지 및 이용료 환급 검토 요청",
                "확인된 이용 기록상 남은 수업에 해당하는 금액은 {{unused_value}}입니다. 계약 해지와 이용료 환급 가능 여부를 검토해 주세요.",
                ["fixture-a:c7"],
            ),
            Route.CARD_COMPANY: (
                "남은 할부금 확인 요청",
                "확인된 남은 할부금은 {{remaining_installment_principal}}입니다. 결제 기록과 남은 청구의 처리 가능 여부를 확인해 주세요.",
                ["installment_act:art16-p2", "installment_act:art16-p3"],
            ),
            Route.SUCCESSOR: (
                "이용권 승계 확인 요청",
                "승계 업체에서 기존 이용권을 계속 사용할 수 있는지 확인해 주세요.",
                ["fixture-a:c3"],
            ),
        }
        drafts = []
        for route in inp.routes:
            title, body, ids = mapping[route]
            if os.getenv("REPLAY_FORCE_WRITER_FAILURE") == "1":
                body += " 총 결제금액은 100원입니다."  # deliberately wrong: validation must retry and reject
            drafts.append(
                WriterDraft(route=route, title=title, body=body, citation_ids=ids)
            )
        return RequestWriterOutput(drafts=drafts)

    return write_requests(inp, generate=format_replay)


from app.main import app

app.state.reviewed_notice_evidence = evidence_for_replay
app.state.writer = writer_for_replay
