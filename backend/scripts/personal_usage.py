"""Callback-based usage metering for evaluation runs.

Counts every chat-model call and tool call that flows through LangChain callbacks
and sums provider-reported token usage. A model call that reports no usage makes
the totals ``None`` (unknown) instead of silently counting it as zero.
"""

from langchain_core.callbacks import BaseCallbackHandler


class UsageMeter(BaseCallbackHandler):
    def __init__(self):
        self.model_calls = 0
        self.tool_calls = 0
        self.unreported = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.models = set()

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.model_calls += 1
        name = (kwargs.get("invocation_params") or {}).get("model") or (
            (serialized or {}).get("kwargs", {}).get("model_name")
        )
        if name:
            self.models.add(str(name))

    def on_llm_start(self, serialized, prompts, **kwargs):
        self.model_calls += 1

    def on_llm_end(self, response, **kwargs):
        usage = None
        try:
            usage = response.generations[0][0].message.usage_metadata
        except (AttributeError, IndexError, TypeError):
            usage = None
        if not usage or not isinstance(usage.get("input_tokens"), int):
            self.unreported += 1
            return
        self.input_tokens += usage["input_tokens"]
        self.output_tokens += usage.get("output_tokens") or 0

    def on_tool_start(self, serialized, input_str, **kwargs):
        self.tool_calls += 1

    def snapshot(self):
        known = self.unreported == 0
        return {
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "usage_unreported_calls": self.unreported,
            "input_tokens": self.input_tokens if known else None,
            "output_tokens": self.output_tokens if known else None,
            "total_tokens": self.input_tokens + self.output_tokens if known else None,
            "models": sorted(self.models),
        }


def metered(fn):
    """Run ``fn(config)`` with a fresh meter; return (result, usage snapshot)."""
    meter = UsageMeter()
    result = fn({"callbacks": [meter]})
    return result, meter.snapshot()
