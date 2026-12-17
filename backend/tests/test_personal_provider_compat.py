"""Provider compatibility without network: real ChatOpenAI / ChatAnthropic objects.

Constructs the actual provider classes with a dummy key and exercises every
capability the bounded path needs. No request is sent (invoke is never called).
"""

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.personal_budget import ExecutionBudget, token_upper_bound
from app.agents.personal_classifier import Candidate

MODELS = ["openai:gpt-4.1-mini", "anthropic:claude-haiku-4-5"]


@pytest.mark.parametrize("name", MODELS)
def test_bounded_path_capabilities(name):
    from langchain.chat_models import init_chat_model

    model = init_chat_model(name, api_key="placeholder-not-a-key", timeout=30, max_retries=0)
    bounded = model.model_copy(update={"max_tokens": 512, "max_retries": 0})
    assert getattr(bounded, "max_tokens", None) == 512
    assert getattr(bounded, "max_retries", None) == 0
    assert model.with_structured_output(Candidate, include_raw=True) is not None


def test_token_upper_bound_is_local_and_conservative():
    messages = [SystemMessage(content="분류하세요"), HumanMessage(content="폐업 안내입니다. " * 50)]
    bound = token_upper_bound(messages)
    # Korean is 3 bytes/char in UTF-8; any BPE token covers at least one byte.
    assert bound >= sum(len(m.content) for m in messages)
    budget = ExecutionBudget(max_tokens=bound + 4095)
    with pytest.raises(TimeoutError):
        budget.reserve(bound + 4096)
