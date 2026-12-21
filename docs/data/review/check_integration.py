"""떼돈 통합 진단. Python 3.12, #20·#25(또는 #28)·#29~32 모듈과 backend 의존성 필요.
python check_integration.py <신뢰하는 통합본 루트>
가상 fixture만 사용한다. 규칙 분류기와 기본 템플릿을 검사하며 실제 API·Postgres 테스트는 포함하지 않는다.
종료 코드 0은 아래 검사 통과, 1은 미충족이다. 의존성이나 경로 오류 시 예외를 표시한다.
"""
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("python check_integration.py <통합본 루트>")
root = Path(sys.argv[1]).resolve(strict=True)
for path in ("backend/app/rag/tools.py", "data/events/s01_closure.json",
             "eval/experiments/hit_at_3.py", "backend/app/agents/personal_grounding.py"):
    if not (root / path).is_file():
        raise SystemExit(f"통합본에 파일 없음 — {path}")
os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                  LANGCHAIN_TRACING="false", OPENAI_API_KEY="", LANGSMITH_API_KEY="")
sys.path[:0] = [str(root / "backend"), str(root / "eval/experiments")]
import hit_at_3 as h
from app.agents import personal_grounding as g
from app.approval.service import approve, DraftError
from app.approval.store import InMemoryStore
from app.graph.notice_graph import run
from app.rag.search import to_row
from app.rag.tools import build_searcher, to_citation, to_grounding_rows
from app.schemas import Notice, Pass
from app.verify.citations import FileCorpus, RowsCorpus, hold_reason, validate_citations

failed = []
def check(name, valid, detail=""):
    print("OK  " if valid else "검토", name, detail)
    if not valid:
        failed.append(name)

def read(name):
    return json.loads((root / name).read_text(encoding="utf-8"))

def retrieval():
    today = date(2026, 12, 18)
    path = root / "data/sources"
    s = build_searcher(path, embedder=None, settings=object())
    rows = [to_row(c, 1, i) for i, c in enumerate(s.index.chunks.values(), 1)]
    corpus = FileCorpus(path)
    ev, bad = g.from_search_results(to_grounding_rows(rows))
    check("검색 행 변환", len(ev) == len(rows) > 0 and not bad, (len(ev), len(bad)))
    citations = [to_citation(r, r["text"]) for r in rows]
    result = validate_citations(citations, as_of=today, corpus=corpus)
    check("고정 판본 자기 원문 일치", len(result.passed) == len(rows) > 0, len(result.rejected))
    empty = validate_citations([], as_of=today, corpus=corpus)
    check("필수 ID를 지정하면 빈 인용 차단", bool(hold_reason(empty, ["mandatory"])))
    print("필수 ID 미지정 시 빈 인용 hold_reason =", hold_reason(empty))
    q = h.load_questions()["questions"]
    res = h.run_mode(s.search, "bm25", q, h.load_corpus(path), 3)
    if res["status"] != "measured":
        raise RuntimeError(res.get("reason"))
    print("BM25", h.summarize(res["per_question"], 3))
    d = {"effective_until": "2026-12-18"}
    check("평가기 종료일 제외", h.effective_violation(d, "2026-12-18"))
    # 가상 공지·계약의 주석만 수동으로 부여한다. 원문은 변경하지 않는다.
    fixture = read("data/fixtures/pass_user_a.json")
    clauses = {r["clause_id"]: r["text"] for r in fixture["contract"]["clauses"]}
    def make(doc, label, body, claim, start):
        return dict(id=doc+":"+label, document_id=doc, article=label, text=body,
                    version="v1", effective_from=start, claims=[claim], applies_to=["pass"])
    raw = {r["id"]: r for r in rows}
    for case, reason, fact, clause in [
        ("s01_closure", "closure_with_remaining", "closure_fact", "c7"),
        ("s03_correction", "succession_notice", "succession_terms", "c3"),
        ("s09_b_suspension", "suspension_affects_agreement", "suspension_fact", "c9"),
    ]:
        a = read(f"data/events/{case}.json")["sources"]["notices"][-1]
        n = make(a["notice_id"], "body", a["body"], fact, a["received_at"][:10])
        claim = "remedy_basis" if clause == "c9" else "refund_basis"
        contract = make("contract:pass-a", clause, clauses[clause], claim, "2026-09-20")
        for other in ([contract, raw["dispute_criteria_sports:art1"]] if clause == "c3" else [contract]):
            pair = [n, other]
            evidence, rejected = g.from_search_results(to_grounding_rows(pair))
            kw = dict(as_of=today, agreement_type="pass")
            picks = g.select_citations(reason, evidence, **kw)
            verdict = g.check_grounding(reason, picks, evidence, **kw)
            by_id = {x["id"]: x for x in pair}
            actual = [to_citation(by_id[src], quote) for src, quote, _ in picks]
            verified = validate_citations(actual, as_of=today, corpus=RowsCorpus.from_rows(pair))
            supported = bool(actual and not rejected and not verified.rejected and verdict.ok)
            # c9에는 횟수 유지 문구만 있다. 자동 연장·환급 주장은 승인할 수 없다.
            expected = clause in ("c7", "c3") and other is contract
            check(case+" 근거 "+other["id"], supported == expected,
                  f"규칙 통과={supported}, 예상={expected}, {verdict.failures}")

async def replay():
    db = InMemoryStore()
    count = db.load_passes(root / "data/fixtures")
    default = db.passes.get("pass-a")
    check("기본 시드 사용자 A", bool(default and default.contract.total_sessions == 40),
          (count, len(db.passes), default.contract.total_sessions if default else None))
    for name in ("s01_closure", "s03_correction", "s04_missing_sessions", "s04_rumor_only",
                 "s09_a_suspension", "s09_b_suspension", "s09_c_suspension"):
        data = read(f"data/events/{name}.json")
        p = Pass.model_validate(read(data["agreement_fixture"]))
        store = InMemoryStore()
        store.passes[p.pass_id] = p
        previous = []
        for obj in data["sources"]["notices"]:
            n = Notice.model_validate(obj)
            cid = store.accept_notice(n, p.pass_id)
            await run(store, cid, n.notice_id, p.pass_id, 0)
            case = store.cases[cid]
            if n.corrects_notice_id:
                check("S03 이전 초안 무효화", bool(previous) and all(
                    store.drafts[x].status == "invalidated" for x in previous))
                for idx, draft_id in enumerate(previous, 1):
                    code = "승인됨"
                    try:
                        approve(store, draft_id)
                    except DraftError as exc:
                        code = exc.code
                    check(f"S03 이전 승인 {idx}", code == "stale" and not store.outbox, code)
            previous = case.draft_ids
        expected = next(iter(data["pm_expected"].values()))
        check(name, case.decision == expected["decision"],
              f"{case.decision} / {expected['decision']} {','.join(case.reasons)}")
        if name == "s03_correction":
            check("승계 사유 재판정", "succession_notice" in case.reasons
                  and "closure_with_remaining" not in case.reasons, case.summary)
        if name == "s01_closure":
            drafts = [store.drafts[x] for x in case.draft_ids]
            check("S01 금액 분리", bool(case.money and case.money.unused_value == 1920000
                  and case.money.remaining_installment_principal == 1600000))
            check("S01 경로", sorted(x.route.value for x in drafts) == sorted(expected["draft_routes"]))
            ids = {c.citation_id for dr in drafts for c in dr.citations}
            check("S01 인용 수 하한만 검사", len(ids) >= expected["minimum_verified_citations"], len(ids))
            for dr in drafts:
                if not dr.citations or dr.missing_info:
                    code = "승인됨"
                    try:
                        approve(store, dr.draft_id)
                    except DraftError as exc:
                        code = exc.code
                    check(f"S01 불완전 승인 차단 {dr.route}", code == "incomplete" and not store.outbox, code)

if __name__ == "__main__":
    retrieval()
    asyncio.run(replay())
    print("검토 항목", len(failed), failed)
    sys.exit(int(bool(failed)))
