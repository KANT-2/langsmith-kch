"""data/sources 코퍼스 형식 계약 검사 (data/README.md "코퍼스 형식")."""

import json
from pathlib import Path

import pytest

from scripts.validate_sources import (
    CLAIMS,
    SOURCES_DIR,
    check_document,
    load_all,
    validate,
)

DOCS = load_all()


def test_corpus_is_not_empty():
    assert DOCS, "data/sources 에 JSON 문서가 하나도 없음"


def test_whole_corpus_passes_contract():
    assert validate() == []


@pytest.mark.parametrize("path,doc", DOCS, ids=[p.name for p, _ in DOCS])
def test_each_document(path, doc):
    assert check_document(path, doc) == []
    assert doc["license"].strip()
    assert doc["effective_until"] is None or doc["effective_until"] > doc["effective_from"]


def test_article_ids_unique_across_corpus():
    ids = [a["article_id"] for _, d in DOCS for a in d["articles"]]
    assert len(ids) == len(set(ids))


def test_files_are_utf8_lf():
    for path in SOURCES_DIR.glob("*/*.json"):
        raw = path.read_bytes()
        assert b"\r\n" not in raw, path.name
        raw.decode("utf-8")


def test_grounding_claims_have_evidence():
    """PR #20 REQUIRED_SUPPORT 의 법령 쪽 태그는 코퍼스에 근거가 하나 이상 있어야 한다."""
    tagged = {c for _, d in DOCS for a in d["articles"] for c in a["claims"]}
    for claim in ("refund_basis", "installment_defense"):
        assert claim in tagged, claim


# --- 검사기가 실제로 잡는지 (잘못된 문서) ---


def _good():
    return {
        "source_id": "sample_act",
        "title": "예시",
        "kind": "law",
        "issuer": "기관",
        "url": "https://example.org",
        "version": "2026-01-01",
        "effective_from": "2026-01-01",
        "effective_until": None,
        "repealed": False,
        "retrieved_at": "2026-12-18",
        "license": "저작권법 제7조",
        "articles": [
            {
                "article_id": "sample_act:art1-p1",
                "article": "제1조 제1항",
                "heading": "목적",
                "text": "본문",
                "applies_to": ["pass"],
                "claims": ["refund_basis"],
            }
        ],
    }


PATH = Path("laws/sample_act.json")


def test_good_sample_passes():
    assert check_document(PATH, _good()) == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(license=""),
        lambda d: d.update(version="2026.1.1"),
        lambda d: d.update(effective_from="2026-02-30"),
        lambda d: d.update(effective_until="2025-01-01"),
        lambda d: d.update(kind="guide"),
        lambda d: d.pop("retrieved_at"),
        lambda d: d.update(extra=1),
        lambda d: d["articles"][0].update(article_id="other:art1"),
        lambda d: d["articles"][0].update(article_id="sample_act:1"),
        lambda d: d["articles"][0].update(claims=["closure_fact"]),
        lambda d: d["articles"][0].update(applies_to=[]),
        lambda d: d["articles"][0].update(claims=["loan_interest"]),
        lambda d: d["articles"][0].update(text=" "),
        lambda d: d.update(articles=[]),
    ],
)
def test_bad_samples_fail(mutate):
    doc = json.loads(json.dumps(_good()))
    mutate(doc)
    assert check_document(PATH, doc)


def test_claim_vocabulary_excludes_notice_facts():
    assert not {"closure_fact", "suspension_fact"} & CLAIMS
