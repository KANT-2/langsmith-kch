"""Per-run model/tool reservations; no reservation may be settled twice."""

from dataclasses import dataclass, field
from threading import Lock
from time import monotonic


@dataclass
class ExecutionBudget:
    max_calls: int = 12
    max_tokens: int = 20000
    max_seconds: float = 90
    calls: int = 0
    tokens: int = 0
    started: float = field(default_factory=monotonic)
    _pending: dict[int, int] = field(default_factory=dict, init=False, repr=False)
    closed: bool = field(default=False, init=False)

    _lock: Lock = field(default_factory=Lock, init=False, repr=False, compare=False)

    def remaining_seconds(self):
        remaining = self.max_seconds - (monotonic() - self.started)
        if remaining <= 0:
            raise TimeoutError("execution deadline exceeded")
        return remaining

    def check_time(self):
        self.remaining_seconds()

    def close(self):
        """Refuse every later reservation, e.g. from work abandoned at the deadline."""
        with self._lock:
            self.closed = True

    def reserve(self, token_ceiling: int = 0):
        with self._lock:
            if self.closed:
                raise TimeoutError("execution budget closed")
            self.check_time()
            if type(token_ceiling) is not int or token_ceiling < 0:
                raise ValueError("invalid token reservation")
            if self.calls >= self.max_calls or self.tokens + token_ceiling > self.max_tokens:
                raise TimeoutError("execution budget exhausted")
            self.calls += 1
            self.tokens += token_ceiling
            self._pending[self.calls] = token_ceiling
            return self.calls

    def settle(self, reservation: int, actual: int):
        with self._lock:
            if reservation not in self._pending:
                raise ValueError("unknown or settled reservation")
            ceiling = self._pending[reservation]
            if type(actual) is not int or not 0 <= actual <= ceiling:
                raise ValueError("invalid token accounting")
            del self._pending[reservation]
            self.tokens += actual - ceiling
            self.check_time()


def run_with_deadline(budget, fn, /, *args, **kwargs):
    """Return ``fn(...)`` or raise TimeoutError when the run deadline passes.

    Per-call timeouts only bound each model request; a slow tool, search adapter or
    graph step could still hold the caller past ``max_seconds``. This waits at most
    the remaining run time. Work still running at the deadline is abandoned (Python
    threads cannot be killed) and the budget is closed, so it cannot start another
    model or tool call, and its result is never returned to the host.
    """
    import contextvars
    import threading

    remaining = budget.remaining_seconds()
    outcome = {}
    context = contextvars.copy_context()  # keep tracing/callback context

    def target():
        try:
            outcome["value"] = context.run(fn, *args, **kwargs)
        except BaseException as exc:  # re-raised in the caller's thread
            outcome["error"] = exc

    worker = threading.Thread(target=target, name="personal-run", daemon=True)
    worker.start()
    worker.join(remaining)
    if worker.is_alive():
        budget.close()
        raise TimeoutError("execution deadline exceeded")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


def token_upper_bound(messages) -> int:
    """Local, provider-independent upper bound for input tokens.

    BPE tokenizers never emit more tokens than UTF-8 bytes, so the byte count (plus a
    small per-message overhead for roles and framing) bounds the real count. Unlike a
    provider token counter this makes no network call: OpenAI's counter downloads a
    tokenizer file and Anthropic's calls a paid API, neither of which the budget sees.
    """
    import json

    total = 0
    for message in messages:
        content = getattr(message, "content", message)
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        total += len(text.encode("utf-8")) + 16
        calls = getattr(message, "tool_calls", None)
        if calls:
            total += len(json.dumps(calls, ensure_ascii=False).encode("utf-8"))
        extra = getattr(message, "additional_kwargs", None)
        if extra:
            total += len(json.dumps(extra, ensure_ascii=False, default=str).encode("utf-8"))
    return total


def bounded_model(model, budget):
    """Apply and verify provider limits before dispatch; never silently retry."""
    if not hasattr(model, "model_copy"):
        raise ValueError("model cannot enforce execution limits")
    fields = getattr(type(model), "model_fields", {})
    timeout_field = "request_timeout" if "request_timeout" in fields else "timeout"
    remaining = budget.remaining_seconds()
    limits = {"max_tokens": 512, "max_retries": 0, timeout_field: remaining}
    # OpenAI SDK clients are created at model initialization; copying fields alone
    # does not change their transport timeout or retry configuration.
    if type(model).__module__.startswith("langchain_openai"):
        limits["client"] = None
        limits["async_client"] = None
        limits["root_client"] = None
        limits["root_async_client"] = None
        bounded = type(model).model_validate({**model.__dict__, **limits})
        limits = {k: v for k, v in limits.items() if not k.endswith("client")}
    else:
        bounded = model.model_copy(update=limits)
    if any(getattr(bounded, key, None) != value for key, value in limits.items()):
        raise ValueError("provider execution limits unavailable")
    return bounded


# Providers add hidden system tokens whenever tools or structured output are present
# (Anthropic documents a few hundred). The serialized schema alone does not cover them.
TOOL_USE_OVERHEAD = 512


def tool_schema_upper_bound(tools) -> int:
    """Reserve serialized tool definitions, including descriptions and argument schemas.

    The same definition is serialized differently per provider: OpenAI strict
    structured output sends the full JSON schema (titles, additionalProperties),
    which is larger than the trimmed tool form. Reserve the larger of the two, plus
    per-tool framing and the hidden per-request tool-use overhead.
    """
    import json

    from langchain_core.utils.function_calling import convert_to_openai_tool
    from pydantic import BaseModel

    def size(value) -> int:
        return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def strict_objects(node):
        # Strict mode closes every object schema, nested definitions included.
        if isinstance(node, dict):
            node = {key: strict_objects(value) for key, value in node.items()}
            if node.get("type") == "object":
                node["additionalProperties"] = False
            return node
        if isinstance(node, list):
            return [strict_objects(value) for value in node]
        return node

    tools = list(tools or [])
    total = 0
    for tool in tools:
        sizes = [size(convert_to_openai_tool(tool))]
        if isinstance(tool, type) and issubclass(tool, BaseModel):
            schema = strict_objects(tool.model_json_schema())
            sizes.append(
                size(
                    {
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": tool.__name__,
                                "schema": schema,
                                "strict": True,
                            },
                        }
                    }
                )
            )
        total += max(sizes) + 128
    return total + TOOL_USE_OVERHEAD if tools else 0
