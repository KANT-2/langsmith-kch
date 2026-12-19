"""Provider compatibility without network: real ChatOpenAI / ChatAnthropic objects.

Constructs the actual provider classes with a dummy key and exercises every
capability the bounded path needs. No request is sent (invoke is never called).
"""

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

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


def test_remaining_time_and_provider_limits(monkeypatch):
    from types import SimpleNamespace

    from app.agents import personal_budget

    budget = ExecutionBudget(started=0)
    monkeypatch.setattr(personal_budget, "monotonic", lambda: 89.0)

    class Model:
        def model_copy(self, *, update):
            return SimpleNamespace(**update)

    bounded = personal_budget.bounded_model(Model(), budget)
    assert bounded.timeout == 1 and bounded.max_retries == 0 and bounded.max_tokens == 512
    monkeypatch.setattr(personal_budget, "monotonic", lambda: 90.0)
    with pytest.raises(TimeoutError):
        personal_budget.bounded_model(Model(), budget)


def test_provider_ignoring_retry_limit_is_rejected():
    from types import SimpleNamespace

    from app.agents.personal_budget import bounded_model

    class Model:
        def model_copy(self, *, update):
            return SimpleNamespace(**dict(update, max_retries=2))

    with pytest.raises(ValueError, match="execution limits"):
        bounded_model(Model(), ExecutionBudget())


def test_openai_transport_limits_are_applied_without_network():
    from langchain_openai import ChatOpenAI

    from app.agents.personal_budget import bounded_model

    model = ChatOpenAI(model="gpt-4.1-mini", api_key="placeholder", timeout=120, max_retries=2)
    bounded = bounded_model(model, ExecutionBudget(max_seconds=10))
    assert bounded.root_client is not model.root_client
    assert bounded.root_client.max_retries == 0
    assert bounded.root_async_client.max_retries == 0
    assert 0 < bounded.root_client.timeout <= 10
    assert 0 < bounded.root_async_client.timeout <= 10
    assert bounded.max_tokens == 512


def test_anthropic_transport_limits_are_applied_without_network():
    from langchain_anthropic import ChatAnthropic

    from app.agents.personal_budget import bounded_model

    model = ChatAnthropic(
        model="claude-haiku-4-5", api_key="placeholder", timeout=120, max_retries=2
    )
    assert model._client.max_retries == 2  # cached SDK client, as after a first call
    bounded = bounded_model(model, ExecutionBudget(max_seconds=10))
    for client in (bounded._client, bounded._async_client):
        assert client is not model._client
        assert client.max_retries == 0
        assert 0 < client.timeout <= 10
    assert bounded.max_tokens == 512


def test_unverified_provider_package_fails_closed():
    from app.agents.personal_budget import bounded_model

    class Other:
        def model_copy(self, *, update):
            copy = Other()
            copy.__dict__.update(update)
            return copy

    Other.__module__ = "langchain_otherprovider.chat_models"
    with pytest.raises(ValueError, match="execution limits"):
        bounded_model(Other(), ExecutionBudget())


class AppOpenAI(ChatOpenAI):
    """An app-level wrapper class, as hosts often define in their own module."""


class AppAnthropic(ChatAnthropic):
    pass


@pytest.mark.parametrize(
    "cls,kwargs",
    [
        (AppOpenAI, dict(model="gpt-4.1-mini")),
        (AppAnthropic, dict(model="claude-haiku-4-5")),
    ],
)
def test_app_subclass_of_provider_gets_transport_limits(cls, kwargs):
    from app.agents.personal_budget import bounded_model

    model = cls(api_key="placeholder", timeout=120, max_retries=2, **kwargs)
    assert cls.__module__ == __name__  # not a provider module itself
    bounded = bounded_model(model, ExecutionBudget(max_seconds=10))
    assert type(bounded) is cls
    clients = [
        getattr(bounded, name, None)
        for name in ("root_client", "root_async_client", "_client", "_async_client")
    ]
    clients = [client for client in clients if client is not None]
    assert clients
    for client in clients:
        assert client.max_retries == 0
        assert 0 < client.timeout <= 10


def test_subclass_of_unverified_provider_fails_closed():
    from app.agents.personal_budget import bounded_model

    class Base:
        def model_copy(self, *, update):
            copy = type(self)()
            copy.__dict__.update(update)
            return copy

    Base.__module__ = "langchain_otherprovider.chat_models"

    class AppModel(Base):
        pass

    with pytest.raises(ValueError, match="execution limits"):
        bounded_model(AppModel(), ExecutionBudget())


def test_custom_model_whose_sdk_client_keeps_retries_fails_closed():
    from types import SimpleNamespace

    from app.agents.personal_budget import bounded_model

    class Wrapper:
        def __init__(self):
            self._client = SimpleNamespace(max_retries=2, timeout=None)

        def model_copy(self, *, update):
            copy = Wrapper()
            copy.__dict__.update(update)
            return copy

    with pytest.raises(ValueError, match="execution limits"):
        bounded_model(Wrapper(), ExecutionBudget())


def test_tool_schema_reservation_includes_description():
    from app.agents.personal_budget import tool_schema_upper_bound

    schema = {
        "type": "function",
        "function": {
            "name": "lookup",
            "description": "가" * 1000,
            "parameters": {"type": "object", "properties": {}},
        },
    }
    assert tool_schema_upper_bound([schema]) >= 3000


def _find_model_binding(runnable):
    """Locate the chat-model binding that with_structured_output wraps."""
    from langchain_core.language_models import BaseChatModel
    from langchain_core.runnables import RunnableBinding

    if isinstance(runnable, RunnableBinding) and isinstance(runnable.bound, BaseChatModel):
        return runnable
    children = []
    for attr in ("first", "middle", "last", "bound", "steps__"):
        value = getattr(runnable, attr, None)
        if isinstance(value, dict):
            children.extend(value.values())
        elif isinstance(value, list):
            children.extend(value)
        elif value is not None:
            children.append(value)
    for child in children:
        found = _find_model_binding(child)
        if found is not None:
            return found
    return None


def _structured_output_wire_bytes(name) -> int:
    """Bytes of the structured-output fields each provider actually sends (offline)."""
    import json

    from langchain.chat_models import init_chat_model
    from langchain_core.messages import HumanMessage

    model = init_chat_model(name, api_key="placeholder-not-a-key")
    structured = model.with_structured_output(Candidate, include_raw=True)
    bound = _find_model_binding(structured)
    payload = bound.bound._get_request_payload([HumanMessage(content="x")], **bound.kwargs)
    if name.startswith("openai"):
        from openai.lib._parsing._completions import type_to_response_format_param

        fmt = payload["response_format"]
        sent = {
            "response_format": fmt if isinstance(fmt, dict) else type_to_response_format_param(fmt)
        }
    else:
        sent = {key: payload[key] for key in ("tools", "tool_choice")}
    return len(json.dumps(sent, ensure_ascii=False).encode("utf-8"))


@pytest.mark.parametrize("name", MODELS)
def test_classifier_schema_reservation_covers_provider_wire_format(name):
    from app.agents.personal_budget import TOOL_USE_OVERHEAD, tool_schema_upper_bound

    reserved = tool_schema_upper_bound([Candidate])
    assert reserved - TOOL_USE_OVERHEAD >= _structured_output_wire_bytes(name)


def test_classifier_reserves_input_schema_and_output_ceiling():
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.agents import personal_classifier
    from app.agents.personal_budget import token_upper_bound, tool_schema_upper_bound

    class StopBeforeDispatch(Exception):
        pass

    class Budget:
        def reserve(self, ceiling):
            self.ceiling = ceiling
            raise StopBeforeDispatch

    class Model:
        def model_copy(self, *, update):
            raise AssertionError("must reserve before binding the model")

    budget = Budget()
    with pytest.raises(StopBeforeDispatch):
        personal_classifier.classify_message("폐업 안내", Model(), budget=budget)
    messages = [
        SystemMessage(content=personal_classifier.SYSTEM_PROMPT),
        HumanMessage(content="폐업 안내"),
    ]
    expected = token_upper_bound(messages) + tool_schema_upper_bound([Candidate]) + 512
    assert budget.ceiling == expected


@pytest.mark.parametrize("status", [429, 500])
def test_openai_bounded_model_sends_exactly_one_request_on_errors(status):
    """Controlled HTTP transport: rate limits and server errors are never retried."""
    import httpx
    from langchain_openai import ChatOpenAI

    from app.agents.personal_budget import bounded_model

    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(status, json={"error": {"type": "x", "message": "x"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    model = ChatOpenAI(
        model="gpt-4.1-mini", api_key="placeholder", http_client=client, max_retries=3
    )
    bounded = bounded_model(model, ExecutionBudget(max_seconds=10))
    with pytest.raises(Exception):  # noqa: B017 - SDK error class differs by status
        bounded.invoke("x")
    assert seen == ["/v1/chat/completions"]
