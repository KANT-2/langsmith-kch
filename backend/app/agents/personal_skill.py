"""Expose a read-only policy tool to the host's Deep Agents skill configuration."""

import re
from copy import deepcopy
from functools import lru_cache

from .personal_policy import evaluate

SKILL_SOURCE = "/skills/silence-policy/"


def personal_policy_tool(authorized_facts: dict):
    """Bind facts from authenticated server context, not model tool arguments."""
    from langchain_core.tools import tool

    facts = deepcopy(authorized_facts)
    evaluate(facts)  # fail authorization/invalid input before giving the model a tool

    @tool
    def check_personal_policy() -> dict:
        """Return the authoritative plan for the current authorized promise event."""
        return evaluate(facts).as_dict()

    return check_personal_policy


def build_personal_skill_agent(
    model, authorized_facts: dict, skill_root, *, budget=None, max_delegations: int = 1
):
    """Build a Deep Agents reader scoped to the policy skill directory."""
    from pathlib import Path

    from deepagents import create_deep_agent
    from deepagents.backends import FilesystemBackend
    from deepagents.middleware.filesystem import FilesystemPermission

    root = Path(skill_root).resolve()
    if not (root / "silence-policy" / "SKILL.md").is_file():
        raise ValueError("silence-policy skill missing")
    from deepagents.middleware.subagents import GENERAL_PURPOSE_SUBAGENT

    # The default general-purpose subagent would run outside the run budget, so it is
    # declared explicitly with the same budget middleware. It inherits the parent's
    # tools and write-deny permissions; its output is explanatory only.
    from .personal_budget import ExecutionBudget

    budget = budget if budget is not None else ExecutionBudget()
    bounded = budget_middleware(budget)
    delegate = {
        **GENERAL_PURPOSE_SUBAGENT,
        "system_prompt": (
            "You only read the policy skill and explain. You cannot change verified "
            "facts, decide differently from check_personal_policy, write files or send "
            "anything. Delegation is not allowed from here."
        ),
        # The subagent may not delegate again; delegation depth is 1.
        "middleware": [tool_allowlist_middleware(), *bounded, delegation_limit_middleware(0)],
    }
    agent = create_deep_agent(
        model=model,
        subagents=[delegate],
        middleware=[
            tool_allowlist_middleware(),
            *bounded,
            delegation_limit_middleware(max_delegations),
        ],
        tools=[personal_policy_tool(authorized_facts)],
        skills=["/"],
        backend=FilesystemBackend(root_dir=root, virtual_mode=True),
        permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="deny")],
        system_prompt=(
            "Use check_personal_policy to obtain the decision. "
            "Do not infer a different decision, modify state, or send anything. "
            "Your response is explanatory only; the host uses the verified plan."
        ),
    )
    # The host runner must hold the run to the same budget the middleware charges.
    agent.personal_budget = budget
    return agent


def explain_policy(
    model, authorized_facts: dict, skill_root, question: str, *, max_delegations=1, retries=1
):
    """One host call = one fresh budget and agent, so no run inherits another's spending."""
    from .personal_budget import ExecutionBudget

    budget = ExecutionBudget()
    agent = build_personal_skill_agent(
        model, authorized_facts, skill_root, budget=budget, max_delegations=max_delegations
    )
    return run_skill_agent(agent, authorized_facts, question, retries=retries, budget=budget)


def _final_request_meter(budget, reservation, schema_tokens):
    """Callback that sizes the request the provider actually receives.

    Deep Agents puts its tail middleware (skills index, prompt caching, memory) inside
    the user middleware, so the request a user middleware sees is not the one sent.
    ``on_chat_model_start`` runs in the model call itself, after every middleware,
    with the final messages; the reservation is raised to cover them before anything
    is sent, or the call is refused. One reservation covers exactly one request.
    """
    from langchain_core.callbacks import BaseCallbackHandler

    from .personal_budget import output_limit, token_upper_bound, tool_schema_upper_bound

    class PersonalRequestMeter(BaseCallbackHandler):
        raise_error = True  # a refused reservation must stop the request
        run_inline = True
        personal_request_meter = True

        def __init__(self):
            self.requests = 0
            self.active = True

        def on_chat_model_start(self, serialized, messages, **kwargs):
            if not self.active:
                return  # left behind on a model object that was mutated in place
            self.requests += 1
            if self.requests > 1 or len(messages) != 1:
                raise ValueError("one reservation covers one model request")
            params = kwargs.get("invocation_params") or {}
            tools = params.get("tools") or params.get("functions") or []
            sent_tools = tool_schema_upper_bound(tools) if tools else 0
            ceiling = token_upper_bound(messages[0]) + max(schema_tokens, sent_tools)
            ceiling += output_limit(budget)
            budget.extend(reservation, ceiling)

        def on_llm_start(self, serialized, prompts, **kwargs):
            if self.active:
                raise ValueError("unmetered completion request")

    return PersonalRequestMeter()


def _with_meter(model, meter):
    from langchain_core.callbacks import BaseCallbackManager

    def stale(handler):
        return getattr(handler, "personal_request_meter", False)

    callbacks = getattr(model, "callbacks", None)
    if callbacks is None or isinstance(callbacks, list):
        callbacks = [*(h for h in callbacks or [] if not stale(h)), meter]
    elif isinstance(callbacks, BaseCallbackManager):
        callbacks = callbacks.copy()
        for handler in [h for h in callbacks.handlers if stale(h)]:
            callbacks.remove_handler(handler)
        callbacks.add_handler(meter, inherit=False)
    else:
        raise ValueError("model callbacks cannot be metered")
    metered = model.model_copy(update={"callbacks": callbacks})
    if meter not in (getattr(metered, "callbacks", None) or []) and not (
        isinstance(metered.callbacks, BaseCallbackManager) and meter in metered.callbacks.handlers
    ):
        raise ValueError("model callbacks cannot be metered")
    return metered


def budget_middleware(budget):
    """Bound actual Deep Agents model and tool dispatch, including retries."""
    from langchain.agents.middleware import wrap_model_call, wrap_tool_call

    @wrap_model_call
    def bounded_model(request, handler):
        model = request.model
        if not hasattr(model, "model_copy"):
            raise ValueError("model cannot enforce token ceiling")
        messages = list(request.messages)
        if request.system_message is not None:
            messages.insert(0, request.system_message)
        from .personal_budget import bounded_model as limit_model
        from .personal_budget import output_limit, token_upper_bound, tool_schema_upper_bound

        schema_tokens = tool_schema_upper_bound(request.tools)
        reservation = budget.reserve(
            token_upper_bound(messages) + schema_tokens + output_limit(budget)
        )
        meter = _final_request_meter(budget, reservation, schema_tokens)
        bounded = _with_meter(limit_model(model, budget), meter)
        try:
            response = handler(request.override(model=bounded))
        finally:
            meter.active = False
        total = 0
        for message in response.result:
            metrics = getattr(message, "usage_metadata", None)
            if metrics is None:
                raise ValueError("provider usage unavailable")
            total += metrics["input_tokens"] + metrics["output_tokens"]
        # Record what the provider reported even beyond the reservation, then fail.
        budget.charge(reservation, total)
        if meter.requests != 1:
            raise ValueError("model request was not metered")
        return response

    @wrap_tool_call
    def bounded_tool(request, handler):
        reservation = budget.reserve()
        response = handler(request)
        budget.settle(reservation, 0)
        return response

    return [bounded_model, bounded_tool]


# The explainer only reads the policy skill. Write, edit, delete and search tools are
# denied by permissions anyway; offering their schemas cost ~6 KB of every model
# call's reservation and invited calls that could only fail.
READ_ONLY_TOOLS = frozenset({"ls", "read_file", "task", "check_personal_policy"})


def tool_allowlist_middleware(allowed=READ_ONLY_TOOLS):
    """Offer only allowlisted tools to the model and refuse any other tool call."""
    from langchain.agents.middleware import AgentMiddleware
    from langchain_core.messages import ToolMessage

    allowed = frozenset(allowed)

    def tool_name(tool):
        if isinstance(tool, dict):
            return tool.get("name") or (tool.get("function") or {}).get("name")
        return getattr(tool, "name", None)

    class PersonalToolAllowlist(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            tools = [tool for tool in request.tools if tool_name(tool) in allowed]
            return handler(request.override(tools=tools))

        def wrap_tool_call(self, request, handler):
            name = request.tool_call["name"]
            if name not in allowed:
                return ToolMessage(
                    content="tool not available; answer from check_personal_policy",
                    tool_call_id=request.tool_call["id"],
                    name=name,
                    status="error",
                )
            return handler(request)

    return PersonalToolAllowlist()


def delegation_limit_middleware(max_delegations: int):
    """Refuse ``task`` calls beyond the limit with a tool error instead of running them.

    A call whose arguments were rejected never started a subagent, so it gives its slot
    back and is marked ``not_started``. The run budget still bounds repeated bad calls.
    """
    from threading import Lock

    from langchain.agents.middleware import wrap_tool_call
    from langchain_core.messages import ToolMessage

    if type(max_delegations) is not int or max_delegations < 0:
        raise ValueError("invalid delegation limit")
    used = {"n": 0}
    lock = Lock()

    @wrap_tool_call(name="PersonalDelegationLimit")
    def limit(request, handler):
        if request.tool_call["name"] != "task":
            return handler(request)
        with lock:
            if used["n"] >= max_delegations:
                return ToolMessage(
                    content="delegation limit reached; answer from check_personal_policy",
                    tool_call_id=request.tool_call["id"],
                    status="error",
                )
            used["n"] += 1
        response = handler(request)
        # The tool node turns only argument errors into an error message; a failure
        # inside the subagent is raised.
        if isinstance(response, ToolMessage) and response.status == "error":
            with lock:
                used["n"] -= 1
            return response.model_copy(
                update={"response_metadata": {**response.response_metadata, "not_started": True}}
            )
        return response

    return limit


DECISIONS = ("ACTION", "SILENT", "HOLD")
# Only a non-ACTION plan's explanation is checked: telling the user to send, submit or
# draft a request contradicts SILENT/HOLD even without the literal decision word.
_REQUEST_INSTRUCTION = re.compile(
    r"(?:보내|발송|제출|전송|신청|접수)\s*(?:하|해)?\s*"
    r"(?:세요|십시오|시면|주세요|\s*주세요|드릴게요|드릴까요|드리겠|드릴|할게요|할까요|하겠|겠습니다"
    r"|볼까요|합시다|하시죠|요\b|요$|요[.!])"
    r"|요청(?:서|문|을|를)?\s*(?:을|를)?\s*(?:보내|작성|제출|발송|전송|넣)"
    r"(?!\s*(?:지\s*않|지\s*마|지\s*말|ㄹ\s*필요|을\s*필요|할\s*필요|실\s*필요))"
    r"|작성해\s*(?:보내|드릴|드리겠|두었|뒀|놓았|놨)"
    r"|(?:환불|해지|반환)(?:을|를)?\s*(?:요청|청구|신청)\s*(?:하세요|하십시오|해\s*주세요|할게요|해\s*드릴)"
)


def instructs_request(text: str) -> bool:
    """True when an explanation tells the user (or the agent) to send or draft a request."""
    return bool(_REQUEST_INSTRUCTION.search(text))


@lru_cache(maxsize=1)
def _retryable_errors():
    """Provider *connection* failures, where no request reached the model.

    Imported lazily and optionally: a host without a provider package simply does
    not have its errors. Timeouts are excluded in ``_is_retryable``: a request that
    timed out may have been processed, and its time came out of the run budget.
    """
    import importlib

    errors = [ConnectionError]
    for module, names in (
        ("openai", ("APIConnectionError",)),
        ("anthropic", ("APIConnectionError",)),
        ("httpx", ("ConnectError", "ConnectTimeout")),
    ):
        try:
            loaded = importlib.import_module(module)
        except ImportError:
            continue
        errors.extend(
            getattr(loaded, name) for name in names if isinstance(getattr(loaded, name, None), type)
        )
    return tuple(errors)


@lru_cache(maxsize=1)
def _never_retried():
    import importlib

    errors = [TimeoutError]
    for module in ("openai", "anthropic"):
        try:
            errors.append(importlib.import_module(module).APITimeoutError)
        except (ImportError, AttributeError):
            continue
    return tuple(errors)


def _is_retryable(exc) -> bool:
    if isinstance(exc, TimeoutError):  # 예산·시간 초과. SDK를 새로 읽느라 기다리지 않는다
        return False
    if isinstance(exc, _never_retried()):
        return False
    import importlib

    try:  # a connect timeout never reached the provider; any other timeout may have
        httpx = importlib.import_module("httpx")
        if isinstance(exc, httpx.TimeoutException) and not isinstance(exc, httpx.ConnectTimeout):
            return False
    except ImportError:
        pass
    return isinstance(exc, _retryable_errors())


def __getattr__(name):
    # ``RETRYABLE`` stays importable, built lazily so provider SDKs load only on use.
    if name == "RETRYABLE":
        return _retryable_errors()
    raise AttributeError(name)


def run_skill_agent(agent, authorized_facts: dict, question: str, *, retries: int = 1, budget=None):
    """Host entry for the Deep Agents explainer.

    The decision always comes from the deterministic policy on verified facts. The
    agent only adds an explanation. Any failure (budget, timeout, provider error,
    malformed or contradicting answer) returns HOLD ``execution_failed`` so no
    request can be drafted from a failed run. Only provider connection errors are
    retried, at most ``retries`` times, inside the same run budget.
    """
    import json

    from langchain_core.messages import AIMessage, ToolMessage

    from .personal_budget import ExecutionBudget, run_with_deadline
    from .personal_policy import Plan

    if type(retries) is not int or not 0 <= retries <= 1:
        raise ValueError("invalid retry limit")
    plan = evaluate(deepcopy(authorized_facts)).as_dict()  # PermissionError propagates
    bound = getattr(agent, "personal_budget", None)
    if budget is None:
        budget = bound if bound is not None else ExecutionBudget()
    elif bound is not None and budget is not bound:
        raise ValueError("runner and agent middleware must share one budget")
    attempts = 0
    while True:
        attempts += 1
        try:
            budget.check_time()
            result = run_with_deadline(
                budget, agent.invoke, {"messages": [{"role": "user", "content": question}]}
            )
            budget.check_time()
            break
        except PermissionError:
            raise
        except Exception as exc:
            if not _is_retryable(exc) or attempts > retries:
                return _failed(Plan, type(exc).__name__, attempts)
    messages = result.get("messages", []) if isinstance(result, dict) else []
    final = next(
        (m for m in reversed(messages) if isinstance(m, AIMessage) and not m.tool_calls), None
    )
    # Responses API 답은 글자가 아니라 블록 목록이다. text는 두 모양 모두에서 글자만 꺼낸다
    text = str(final.text) if final is not None else ""
    if not text.strip():
        return _failed(Plan, "invalid_agent_response", attempts)
    others = [d for d in DECISIONS if d != plan["decision"] and d in text]
    if others or (plan["decision"] != "ACTION" and instructs_request(text)):
        return _failed(Plan, "contradicts_plan", attempts)
    calls = set()
    verified = False
    for message in messages:
        if isinstance(message, AIMessage):
            calls.update(
                call["id"]
                for call in message.tool_calls
                if call["name"] == "check_personal_policy" and not call["args"]
            )
        elif (
            isinstance(message, ToolMessage)
            and message.name == "check_personal_policy"
            and message.status == "success"
            and message.tool_call_id in calls
        ):
            calls.remove(message.tool_call_id)
            try:
                verified = json.loads(message.content) == json.loads(json.dumps(plan))
            except (TypeError, ValueError):
                verified = False
            if not verified:
                return _failed(Plan, "policy_tool_mismatch", attempts)
    if not verified:
        return _failed(Plan, "policy_tool_missing", attempts)
    delegations = sum(
        1
        for m in messages
        if isinstance(m, ToolMessage) and m.name == "task" and m.status != "error"
    )
    return {
        "plan": plan,
        "explanation": text,
        "explanation_dropped": None,
        "failure": None,
        "attempts": attempts,
        "delegations": delegations,
    }


def _failed(Plan, failure, attempts):
    hold = Plan("HOLD", "execution_failed", ("설명 생성에 실패했어요. 다시 시도해 주세요.",))
    return {
        "plan": hold.as_dict(),
        "explanation": None,
        "explanation_dropped": None,
        "failure": failure,
        "attempts": attempts,
        "delegations": 0,
    }
