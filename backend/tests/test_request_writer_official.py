"""공식 자료(법제처 생활법령 할부거래 항변권, 공정위 표준약관 보도) 원문을 인용으로 넣고
요청서 검사가 원문과 맞는 문장만 통과시키는지 확인한다. 출처·입력·기대값은 fixture에 있다."""

import json
from pathlib import Path

import pytest

from app.agents.request_writer import check_output
from app.schemas import Citation, RequestWriterOutput
from tests.test_request_writer import good_output, make_input

DATA = json.loads(
    (Path(__file__).parent / "fixtures" / "official_writer_sources.json").read_text("utf-8")
)
FIELDS = ("citation_id", "source_id", "article", "quote", "source_version")
CITATIONS = [Citation(**{k: c[k] for k in FIELDS}) for c in DATA["citations"]]
LABELS = {
    "조항": "고른 인용에 없는 조항",
    "법 이름": "고른 인용에 없는 법 이름",
    "법적 주장": "인용 원문에서 확인되지 않은 법적 주장",
    "확정·보장": "결과를 확정·보장하는 말",
    "금액": "금액을 직접 썼어요",
    "비율": "인용 원문에 없는 비율",
}


def test_sources_are_recorded():
    for c in DATA["citations"]:
        assert c["url"].startswith("https://") and c["source"] and c["quote"]


@pytest.mark.parametrize("case", DATA["cases"], ids=lambda c: c["id"])
def test_draft_checked_against_official_text(case):
    out = good_output()
    draft = out.drafts[0].model_copy(
        update={"body": case["body"], "citation_ids": case["citation_ids"]}
    )
    issues = check_output(
        make_input(citations=CITATIONS), RequestWriterOutput(drafts=[draft, out.drafts[1]])
    )
    found = {k for k, label in LABELS.items() if any(label in i for i in issues)}
    assert found == set(case["expect"]), (case["why"], issues)
