"""법·규정 검색기 (app/rag) 테스트. 표본: tests/fixtures/rag (합성 문장, 실제 법령 아님)."""

import hashlib
import json
import math
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from app.config import ROOT_DIR, Settings
from app.rag.index import (
    BM25Index,
    InMemoryVectorStore,
    VectorStore,
    build_index,
    openai_embedder_from_env,
    tokenize,
)
from app.rag.ingest import CorpusError, chunk_corpus, load_corpus
from app.rag.search import (
    HYBRID_BM25_WEIGHT,
    ROW_FIELDS,
    DenseUnavailable,
    HybridSearcher,
    rrf,
)
from app.rag.tools import build_searcher, build_tools, to_citation, to_grounding_rows
from app.schemas.common import Citation

FIX = Path(__file__).parent / "fixtures" / "rag"
AFTER = "2026-12-18"  # 현행 버전 시행 후
BEFORE = "2026-03-01"  # 옛 버전만 효력


@pytest.fixture(scope="module")
def chunks():
    return chunk_corpus(load_corpus(FIX), max_chars=150)


@pytest.fixture(scope="module")
def bm25(chunks):
    return HybridSearcher(build_index(chunks))


class KeywordTestEmbeddings:
    """테스트 전용 결정적 임베딩 (단어 해시 bag-of-words). 실제 서비스 코드에는 없다:
    Dense·Hybrid의 융합·필터 로직을 키 없이 검증하기 위한 것."""

    dim = 64

    def __init__(self):
        self.calls = 0

    def _vec(self, text):
        v = [0.0] * self.dim
        for tok in tokenize(text):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
        return v

    def embed_documents(self, texts):
        self.calls += 1
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        self.calls += 1
        return self._vec(text)


class BrokenEmbeddings:
    def embed_documents(self, texts):
        raise ConnectionError("no network")

    def embed_query(self, text):
        raise ConnectionError("no network")


@pytest.fixture(scope="module")
def hybrid(chunks):
    return HybridSearcher(build_index(chunks, embedder=KeywordTestEmbeddings(), embedder_reason=""))


def _ids(resp):
    return [r["id"] for r in resp.rows]


# --- 적재 · 청킹 -----------------------------------------------------------------------


def test_chunk_metadata_preserved(chunks):
    by = {c.id: c for c in chunks}
    c = by["syn_pilates_terms:9"]
    assert (c.document_id, c.version, c.effective_from, c.effective_until) == (
        "syn_pilates_terms",
        "2026-07-20",
        "2026-07-20",
        None,
    )
    assert c.kind == "standard_terms" and c.category == "standard_terms"
    assert c.article == "제9조" and c.heading == "폐업 시 환급"
    assert c.claims == ("closure_fact", "refund_basis")
    assert c.applies_to == ("pilates", "yoga")
    assert c.url and c.license and c.title
    old = by["syn_installment_act_2025:16"]
    assert old.effective_until == "2026-07-01"
    assert by["syn_old_guide:1"].repealed is True


def test_long_article_split_by_paragraph_and_item(chunks):
    raw = json.loads((FIX / "laws" / "syn_installment_act.json").read_text("utf-8"))
    original = raw["articles"][0]["text"]
    parts = [c for c in chunks if c.parent_article_id == "syn_installment_act:16"]
    assert [(c.id, c.article) for c in parts] == [
        ("syn_installment_act:16#p1", "제16조 제1항"),
        ("syn_installment_act:16#p2", "제16조 제2항"),
        ("syn_installment_act:16#p2i1", "제16조 제2항 제1호"),
        ("syn_installment_act:16#p2i2", "제16조 제2항 제2호"),
        ("syn_installment_act:16#p2i3", "제16조 제2항 제3호"),
        ("syn_installment_act:16#p3", "제16조 제3항"),
    ]
    for c in parts:  # 원문 그대로의 부분 문자열 (인용 검증이 깨지지 않게)
        assert c.text in original and len(c.text) <= 150
        assert c.document_id == "syn_installment_act" and c.claims  # 메타데이터 복사
    # 짧은 조항은 나누지 않는다
    assert any(c.id == "syn_installment_act:17" for c in chunks)


def test_default_max_chars_keeps_article_whole():
    cs = chunk_corpus(load_corpus(FIX))
    assert "syn_installment_act:16" in {c.id for c in cs}


def _copy(tmp_path):
    root = tmp_path / "sources"
    shutil.copytree(FIX, root)
    return root


def test_corpus_errors_are_not_repaired(tmp_path):
    root = _copy(tmp_path)
    p = root / "laws" / "syn_installment_act.json"
    data = json.loads(p.read_text("utf-8"))

    bad = dict(data, effective_from="2026/07/01")
    p.write_text(json.dumps(bad, ensure_ascii=False), "utf-8")
    with pytest.raises(CorpusError, match="날짜"):
        load_corpus(root)

    bad = {k: v for k, v in data.items() if k != "version"}
    p.write_text(json.dumps(bad, ensure_ascii=False), "utf-8")
    with pytest.raises(CorpusError, match="version"):
        load_corpus(root)

    bad = dict(data, source_id="other_name")
    p.write_text(json.dumps(bad, ensure_ascii=False), "utf-8")
    with pytest.raises(CorpusError, match="파일 이름"):
        load_corpus(root)


def test_duplicate_article_id_across_documents_rejected(tmp_path):
    root = _copy(tmp_path)
    p = root / "laws" / "syn_installment_act.json"
    data = json.loads(p.read_text("utf-8"))
    data["articles"][1]["article_id"] = "syn_pilates_terms:9"
    p.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    with pytest.raises(CorpusError, match="중복"):
        chunk_corpus(load_corpus(root))


def test_real_corpus_loads_if_present():
    """data/sources에 코퍼스(docs/data-sources)가 들어오면 같은 로더로 통과해야 한다."""
    root = ROOT_DIR / "data" / "sources"
    if not any(root.glob("*/*.json")):
        pytest.skip("data/sources에 아직 코퍼스 없음")
    cs = chunk_corpus(load_corpus(root))
    assert cs and all(c.text and c.document_id and c.version for c in cs)


# --- 토큰화 · BM25 ---------------------------------------------------------------------


def test_tokenize_drops_particles_and_keeps_article_refs():
    toks = tokenize("센터가 폐업하면 제16조 제2항에 따라")
    assert "폐업" in toks and "센터" in toks
    assert "가" not in toks and "면" not in toks
    assert "제16조" in toks and "제2항" in toks


def test_bm25_matches_inflected_forms(bm25):
    # 질의 "폐업했어요"와 원문 "폐업하여/폐업한"이 형태소 '폐업'으로 만난다
    resp = bm25.search("센터가 폐업했어요 환급", k=3, mode="bm25", as_of=AFTER)
    assert resp.mode_used == "bm25"
    assert _ids(resp)[0] == "syn_pilates_terms:9"
    assert [r["rank"] for r in resp.rows] == list(range(1, len(resp.rows) + 1))
    scores = [r["score"] for r in resp.rows]
    assert scores == sorted(scores, reverse=True) and scores[0] > 0


def test_bm25_returns_only_matching_docs():
    idx = BM25Index(["a", "b"], ["할부금 지급 거절", "휴업 기간 연장"])
    assert [i for i, _ in idx.scores("할부금")] == ["a"]
    assert idx.scores("전혀 상관없는 우주선") == []


# --- 필터 ------------------------------------------------------------------------------


def test_as_of_picks_version_in_force(bm25):
    q = "사업자 폐업 할부금 지급 거절"
    now = _ids(bm25.search(q, k=10, mode="bm25", as_of=AFTER))
    then = _ids(bm25.search(q, k=10, mode="bm25", as_of=BEFORE))
    assert "syn_installment_act_2025:16" not in now
    assert any(i.startswith("syn_installment_act:16") for i in now)
    assert "syn_installment_act_2025:16" in then
    assert not any(i.startswith("syn_installment_act:") for i in then)


def test_effective_until_is_exclusive_and_from_inclusive(bm25):
    q = "폐업 할부금 지급 거절"
    on_switch = _ids(bm25.search(q, k=10, mode="bm25", as_of="2026-07-01"))
    assert "syn_installment_act_2025:16" not in on_switch  # 종료일 당일엔 효력 없음
    assert any(i.startswith("syn_installment_act:16") for i in on_switch)  # 시작일 당일엔 효력
    day_before = _ids(bm25.search(q, k=10, mode="bm25", as_of=date(2026, 6, 30)))
    assert "syn_installment_act_2025:16" in day_before


def test_repealed_and_future_never_returned(bm25):
    for day in ("2024-06-01", AFTER, "2027-06-01"):
        ids = _ids(bm25.search("폐업 환급", k=20, mode="bm25", as_of=day))
        assert "syn_old_guide:1" not in ids
    assert "syn_fitness_criteria:1" not in _ids(
        bm25.search("헬스장 폐업 환급", k=20, mode="bm25", as_of=AFTER)
    )
    assert "syn_fitness_criteria:1" in _ids(
        bm25.search("헬스장 폐업 환급", k=20, mode="bm25", as_of="2027-01-01")
    )


def test_applies_to_and_kinds_filters(bm25):
    resp = bm25.search("폐업 환급 승계", k=20, mode="bm25", applies_to=["fitness"], as_of=AFTER)
    assert resp.rows and all("fitness" in r["applies_to"] for r in resp.rows)
    assert not any(r["document_id"] == "syn_pilates_terms" for r in resp.rows)
    resp = bm25.search("폐업", k=20, mode="bm25", kinds=["standard_terms"], as_of=AFTER)
    assert resp.rows and {r["kind"] for r in resp.rows} == {"standard_terms"}
    resp = bm25.search("폐업", k=20, mode="bm25", kinds="law", applies_to="pilates", as_of=AFTER)
    assert {r["kind"] for r in resp.rows} == {"law"}


def test_no_match_returns_empty_with_note(bm25):
    resp = bm25.search("폐업", k=3, mode="bm25", kinds=["없는종류"], as_of=AFTER)
    assert resp.rows == [] and resp.notes


def test_bad_inputs(bm25):
    with pytest.raises(ValueError):
        bm25.search("폐업", mode="vector")
    with pytest.raises(ValueError):
        bm25.search("  ")
    with pytest.raises(ValueError):
        bm25.search("폐업", k=0)
    with pytest.raises(ValueError):
        bm25.search("폐업", as_of="2026/12/18")


# --- 모드 ------------------------------------------------------------------------------


def test_rrf_fusion():
    fused = rrf([["a", "b", "c"], ["c", "a"]], k=60)
    assert [i for i, _ in fused] == ["a", "c", "b"]
    assert math.isclose(dict(fused)["a"], 1 / 61 + 1 / 62)


def test_dense_and_hybrid_modes_with_injected_embedder(hybrid):
    assert hybrid.index.dense_available
    d = hybrid.search("휴업 기간 연장", k=2, mode="dense", as_of=AFTER)
    assert d.mode_used == "dense" and _ids(d)[0] == "syn_pilates_terms:10"
    assert -1.0 <= d.rows[0]["score"] <= 1.0
    h = hybrid.search("휴업 기간 연장", k=3, mode="hybrid", as_of=AFTER)
    assert h.mode_used == "hybrid" and h.notes == []
    assert _ids(h)[0] == "syn_pilates_terms:10"
    assert h.rows[0]["score"] <= (HYBRID_BM25_WEIGHT + 1) / 61 + 1e-6  # RRF 점수 범위
    # Dense에도 필터가 먼저 적용된다
    f = hybrid.search("폐업 환급", k=10, mode="dense", as_of=AFTER)
    assert "syn_old_guide:1" not in _ids(f) and "syn_fitness_criteria:1" not in _ids(f)


def test_vector_store_interface():
    s = InMemoryVectorStore()
    assert isinstance(s, VectorStore)
    s.add(["x", "y"], [[1.0, 0.0], [0.0, 1.0]])
    assert s.query([1.0, 0.1], 1) == [("x", pytest.approx(0.995, abs=1e-3))]
    assert [i for i, _ in s.query([1.0, 0.0], 5, allowed={"y"})] == ["y"]
    assert len(s) == 2


# --- 키 없는 환경 ----------------------------------------------------------------------


def test_no_key_marks_dense_unavailable(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(_env_file=None, openai_api_key="", rag_sources_dir=FIX)
    st = openai_embedder_from_env(settings)
    assert st.embedder is None and "OPENAI_API_KEY" in st.reason
    s = build_searcher(settings=settings)  # embedder="env"
    assert not s.index.dense_available
    with pytest.raises(DenseUnavailable, match="OPENAI_API_KEY"):
        s.search("폐업", mode="dense", as_of=AFTER)
    h = s.search("폐업 환급", k=2, mode="hybrid", as_of=AFTER)
    assert h.mode_used == "bm25" and h.dense_available is False
    assert any("Dense 사용 불가" in n for n in h.notes)
    assert h.rows  # BM25 결과는 그대로 나온다


def test_embedding_failure_disables_dense_only(chunks):
    s = HybridSearcher(build_index(chunks, embedder=BrokenEmbeddings(), embedder_reason=""))
    assert not s.index.dense_available and "임베딩 실패" in s.index.dense_reason
    r = s.search("폐업 환급", mode="hybrid", as_of=AFTER)
    assert r.mode_used == "bm25" and r.rows


def test_query_embedding_failure_falls_back(chunks):
    emb = KeywordTestEmbeddings()
    s = HybridSearcher(build_index(chunks, embedder=emb, embedder_reason=""))
    emb.embed_query = BrokenEmbeddings().embed_query
    r = s.search("폐업 환급", mode="hybrid", as_of=AFTER)
    assert r.mode_used == "bm25" and any("질의 임베딩 실패" in n for n in r.notes)
    with pytest.raises(DenseUnavailable):
        s.search("폐업 환급", mode="dense", as_of=AFTER)


# --- 계약 · 변환 -----------------------------------------------------------------------


def test_row_contract_complete(hybrid):
    for mode in ("bm25", "dense", "hybrid"):
        resp = hybrid.search("폐업 할부금 환급", k=5, mode=mode, as_of=AFTER)
        assert resp.rows
        for row in resp.rows:
            assert set(ROW_FIELDS) <= set(row)
            assert isinstance(row["claims"], list) and isinstance(row["applies_to"], list)
            assert type(row["repealed"]) is bool
            date.fromisoformat(row["effective_from"])
            assert row["effective_until"] is None or date.fromisoformat(row["effective_until"])
            json.dumps(row, ensure_ascii=False)  # 도구 출력으로 직렬화 가능


# PR #20 (team/feat/pm-personal-agent) backend/app/agents/personal_grounding.py
# ``from_search_results``의 필드 규칙을 그대로 옮긴 것. 그 PR이 머지되면 실제 함수로 바꾼다.
_ADAPTER_FIELDS = ("id", "text", "document_id", "version", "effective_from")


def _from_search_results_rules(rows):
    accepted, rejected, seen = [], [], set()
    for row in rows or ():
        rid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(row, dict):
            rejected.append((None, "not_a_mapping"))
            continue
        missing = [f for f in _ADAPTER_FIELDS if not row.get(f)]
        if missing:
            rejected.append((rid, "missing:" + ",".join(missing)))
            continue
        if not all(isinstance(row[f], str) and row[f].strip() for f in _ADAPTER_FIELDS):
            rejected.append((rid, "bad_field_type"))
            continue
        if rid in seen:
            rejected.append((rid, "duplicate_id"))
            continue
        try:
            start = date.fromisoformat(row["effective_from"])
            until = (
                date.fromisoformat(row["effective_until"]) if row.get("effective_until") else None
            )
        except (TypeError, ValueError):
            rejected.append((rid, "bad_date"))
            continue
        if until is not None and until < start:
            rejected.append((rid, "bad_date_interval"))
            continue
        bad = None
        for key in ("claims", "contradicts", "applies_to"):
            value = row.get(key, ())
            if not isinstance(value, (list, tuple, set, frozenset)) or not all(
                isinstance(v, str) for v in value
            ):
                bad = f"bad_{key}"
                break
        if bad:
            rejected.append((rid, bad))
            continue
        if row.get("repealed") is not None and type(row["repealed"]) is not bool:
            rejected.append((rid, "bad_repealed"))
            continue
        seen.add(rid)
        accepted.append(rid)
    return accepted, rejected


def test_rows_pass_from_search_results_rules(hybrid, bm25):
    q = "폐업 할부금 환급"
    rows = hybrid.search(q, k=8, mode="hybrid", as_of=AFTER).rows
    rows += bm25.search(q, k=8, mode="bm25", as_of=BEFORE).rows
    rows = list({r["id"]: r for r in rows}.values())
    for given in (rows, to_grounding_rows(rows)):
        accepted, rejected = _from_search_results_rules(given)
        assert rejected == [] and len(accepted) == len(rows)
    g = to_grounding_rows({"results": rows})
    assert set(g[0]) == {
        "id",
        "text",
        "document_id",
        "version",
        "effective_from",
        "effective_until",
        "repealed",
        "claims",
        "contradicts",
        "applies_to",
    }


def test_to_citation(bm25):
    row = bm25.search("폐업 환급", k=1, mode="bm25", applies_to="pilates", as_of=AFTER).rows[0]
    sentence = re.split(r"(?<=[.])\s*", row["text"])[0]
    c = to_citation(row, sentence)
    assert isinstance(c, Citation)
    assert (c.source_id, c.article, c.quote, c.source_version) == (
        row["document_id"],
        row["article"],
        sentence,
        row["version"],
    )
    assert c.citation_id == to_citation(row, sentence).citation_id  # 결정적
    assert c.citation_id.startswith(row["id"])
    with pytest.raises(ValueError, match="원문"):
        to_citation(row, sentence + " (고친 문장)")
    with pytest.raises(ValueError):
        to_citation(row, "")


# --- 도구 ------------------------------------------------------------------------------


def test_tools_invoke(bm25):
    search_rules, read_source = build_tools(bm25)
    assert search_rules.name == "search_rules" and read_source.name == "read_source"
    out = search_rules.invoke(
        {"query": "센터 폐업 환급", "k": 2, "applies_to": ["pilates"], "as_of": AFTER}
    )
    assert out["mode_used"] == "bm25" and out["as_of"] == AFTER
    assert 1 <= len(out["results"]) <= 2
    rid = out["results"][0]["id"]
    got = read_source.invoke({"article_id": rid, "as_of": AFTER})
    assert got["found"] and got["in_force"] and got["results"][0]["id"] == rid


def test_read_source_parent_and_out_of_force(bm25):
    whole = bm25.read("syn_installment_act:16")
    assert whole["found"] and len(whole["results"]) == 6
    old = bm25.read("syn_installment_act_2025:16", as_of=AFTER)
    assert old["found"] and old["in_force"] is False  # 숨기지 않고 효력 없음을 알린다
    assert bm25.read("nope")["found"] is False


def test_default_as_of_is_today(bm25, monkeypatch):
    import app.rag.search as search_mod

    monkeypatch.setattr(search_mod, "today_kst", lambda: date(2026, 3, 1))
    ids = _ids(bm25.search("폐업 할부금 지급 거절", k=10, mode="bm25"))
    assert "syn_installment_act_2025:16" in ids
