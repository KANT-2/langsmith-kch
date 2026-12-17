import pytest

from app.graph.classify import rule_classifier
from app.main import app
from tests.test_flow import client  # noqa: F401 — test_graph.py도 같은 client fixture를 쓴다


@pytest.fixture(autouse=True)
def _no_real_model():
    """테스트는 .env에 키가 있어도 실제 모델을 부르지 않는다 (유료·비결정)."""
    before = getattr(app.state, "classifier", None)
    app.state.classifier = rule_classifier
    yield
    app.state.classifier = before
