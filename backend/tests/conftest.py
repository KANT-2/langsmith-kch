import pytest

from app.config import get_settings
from app.graph.classify import rule_classifier
from app.graph.drafting import rule_writer
from app.graph.evidence import EvidenceFinder
from app.main import app
from tests.test_flow import client  # noqa: F401 — test_graph.py도 같은 client fixture를 쓴다

# 근거 검색은 실제 data/sources로, 임베딩 없이 BM25만 (키·네트워크 없이 결정적). 색인은 한 번만
EVIDENCE = EvidenceFinder(get_settings().rag_sources_dir, embedder=None)


@pytest.fixture(autouse=True)
def _no_real_model():
    """테스트는 .env에 키가 있어도 실제 모델을 부르지 않는다 (유료·비결정)."""
    st = app.state
    before = tuple(getattr(st, k, None) for k in ("classifier", "writer", "evidence"))
    st.classifier, st.writer, st.evidence = rule_classifier, rule_writer, EVIDENCE
    yield
    st.classifier, st.writer, st.evidence = before
