"""Wave 2 / 02b Deep Agents 메인·도구·Personal 통합 테스트 (fake/stub 모델, 네트워크 없음)."""

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from app.agents import main_agent
from app.agents.personal_budget import ExecutionBudget
from app.agents.personal_entry import decide_notice
from app.agents.personal_graph import build_notice_graph
from app.agents.tools import (
    READ_ONLY_TOOL_NAMES,
    build_tools,
    is_forbidden_tool,
    load_verified_context,
)
from app.agents.tracing import trace_config
from app.approval.store import InMemoryStore
from app.graph import personal_step
from app.loans import service as loans
from app.personal import service as personal
from app.schemas import NoticeType, ReasonCode
from tests.test_flow import user
from tests.test_personal_checklist import USAGE, ScriptedModel, candidate

KST = ZoneInfo("Asia/Seoul")
D3 = datetime(2027, 1, 22, 9, 0, tzinfo=KST)
LOAN = {
    "principal": 1_000_000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "fixture-explicit-no-interest",
    "funded": True,
}


class RecordingModel(FakeMessagesListChatModel):
    """받은 도구 목록을 기록하는 가짜 채팅 모델 (실제 모델 호출 없음)."""

    max_tokens: int | None = None
    max_retries: int | None = None
    offered: list = []

    def bind_tools(self, tools, **kwargs):
        object.__setattr__(self, "offered", [getattr(t, "name", t) for t in tools])
        return self

    def model_copy(self, *, update=None, deep=False):
        for key, value in (update or {}).items():
            object.__setattr__(self, key, value)
        return self

    def get_num_tokens_from_messages(self, messages, tools=None):
        return 10


class FakeSearcher:
    def search(self, query, k=3, **kw):
        return {"results": [{"id": "a1", "text": "환불 원문", "document_id": "d1", "score": 1.0}]}

    def read(self, article_id, as_of=None):
        if article_id == "invalid-source":
            raise ValueError("article not found")
        return {"id": article_id, "text": "원문", "effective": True}


def _store(pass_id="pass-a") -> InMemoryStore:
    store = InMemoryStore()
    store.save_pass(user(pass_id))
    return store


def _call(name, args, call_id):
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id}],
        usage_metadata=USAGE,
    )


def _ai(text):
    return AIMessage(content=text, usage_metadata=USAGE)


def _task(subagent_type, call_id):
    return _call("task", {"description": "확인", "subagent_type": subagent_type}, call_id)


# --- 도구: 읽기 전용 · 허용목록 ---------------------------------------------------------


def test_tools_are_read_only_and_never_forbidden():
    store = _store()
    tools = build_tools(store, "pass-a", searcher=FakeSearcher())
    names = {t.name for t in tools}
    assert names <= READ_ONLY_TOOL_NAMES
    assert not any(is_forbidden_tool(n) for n in names)
    assert {"get_contract", "get_payments", "get_usage", "get_memories", "search_rules"} <= names
    # 외부 발송·결제·쓰기 도구 이름은 거부한다 (읽기 도구 get_payments는 아님)
    for bad in ("send_email", "pay_now", "transfer_money", "approve_draft", "write_file", "sms"):
        assert is_forbidden_tool(bad) is True
    for good in ("get_payments", "get_contract", "search_rules", "draft_request"):
        assert is_forbidden_tool(good) is False


def test_tools_read_verified_facts_only():
    store = _store()
    tools = {t.name: t for t in build_tools(store, "pass-a", searcher=FakeSearcher())}
    contract = tools["get_contract"].invoke({})
    assert contract["total_sessions"] == 40 and contract["price"] == 2400000
    payments = tools["get_payments"].invoke({})
    assert payments["method"] == "card_installment"
    usage = tools["get_usage"].invoke({})
    assert usage["remaining_sessions"] == 32 and usage["unused_value"] == 1920000
    rules = tools["search_rules"].invoke({"query": "환불"})
    assert rules["results"][0]["text"] == "환불 원문"
    assert tools["read_source"].invoke({"article_id": "a1"})["text"] == "원문"
    preview = tools["draft_request"].invoke({"route": "business"})
    assert preview["preview_only"] is True and preview["route"] == "business"
    assert tools["build_evidence_list"].invoke({}) == []


def test_tools_expose_confirmed_memories_only_and_isolate_users():
    store_a, store_b = _store("pass-a"), _store("pass-b")
    personal.create_memory(
        store_a, {"scope": "global", "content": "A 확인 기억", "confirmed": True}
    )
    personal.create_memory(store_a, {"scope": "global", "content": "A 미확인 기억"})
    personal.create_memory(
        store_a,
        {"scope": "pass", "pass_id": "pass-a", "content": "A 이용권 기억", "confirmed": True},
    )
    personal.create_memory(
        store_b, {"scope": "global", "content": "B 확인 기억", "confirmed": True}
    )

    tools_a = {t.name: t for t in build_tools(store_a, "pass-a")}
    contents = [m["content"] for m in tools_a["get_memories"].invoke({})]
    assert contents == ["A 확인 기억", "A 이용권 기억"]
    assert "A 미확인 기억" not in contents and "B 확인 기억" not in contents

    # 다른 사용자 저장소의 이용권으로는 도구를 만들 수 없다
    with pytest.raises(ValueError):
        build_tools(store_b, "pass-a")
    ctx_a = load_verified_context(store_a, "pass-a")
    ctx_b = load_verified_context(store_b, "pass-b")
    assert {m["content"] for m in ctx_a["memories"]} == {"A 확인 기억", "A 이용권 기억"}
    assert {m["content"] for m in ctx_b["memories"]} == {"B 확인 기억"}


# --- 메인 에이전트: create_deep_agent + 하위 3역할 ---------------------------------------


def test_main_agent_delegates_to_three_roles_with_allowlisted_tools():
    store = _store()
    budget = ExecutionBudget(max_calls=18)
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인 결과: 40회 이용권"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c5"),
            _ai("규정 확인 결과: 환불 조항"),
            _task("request_writer", "t3"),
            _ai("요청서 미리보기 준비"),
            _ai("요약: 세 역할 결과를 모았어요."),
        ]
    )
    agent = main_agent.build_main_agent(
        model, store, "pass-a", budget=budget, searcher=FakeSearcher()
    )
    out = main_agent.run_main_agent(agent, "계약·결제와 근거·요청서를 확인해 주세요", budget=budget)
    assert out["failure"] is None and out["answer"] == "요약: 세 역할 결과를 모았어요."
    assert out["delegations"] == 3
    assert [t["status"] for t in out["tools"]] == ["success"] * 3
    verified = {t["name"] for t in agent.required_read_audit if t["status"] == "success"}
    assert verified >= {"get_contract", "read_source"}
    # 모델에 열린 도구는 읽기 전용 허용목록 + task 뿐 (파일 쓰기·발송·결제 도구 없음)
    assert set(model.offered) <= set(READ_ONLY_TOOL_NAMES)
    assert "task" in model.offered
    assert not any(is_forbidden_tool(n) for n in model.offered)
    assert not {"write_file", "edit_file", "ls", "read_file"} & set(model.offered)
    assert set(main_agent.ROLE_TOOLS) == {
        "contract_checker",
        "rules_researcher",
        "request_writer",
    }


def _rejected_tasks():
    """12/23 실제 실행처럼 세 역할을 한꺼번에 부르며 없는 인자 task를 넣은 답."""
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "task",
                "args": {"description": "확인", "subagent_type": role, "task": "자세한 지시"},
                "id": f"bad-{role}",
            }
            for role in main_agent.ROLE_TOOLS
        ],
        usage_metadata=USAGE,
    )


def test_rejected_task_arguments_do_not_fail_a_completed_review():
    model = RecordingModel(
        responses=[
            _rejected_tasks(),
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c5"),
            _ai("근거 확인"),
            _task("request_writer", "t3"),
            _ai("요청서 미리보기 준비"),
            _ai("요약: 세 역할 결과를 모았어요."),
        ]
    )
    agent = main_agent.build_main_agent(model, _store(), "pass-a", searcher=FakeSearcher())
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] is None and out["answer"] == "요약: 세 역할 결과를 모았어요."
    assert out["delegations"] == 3


def test_rejected_task_arguments_never_count_as_a_finished_role():
    model = RecordingModel(
        responses=[
            _rejected_tasks(),
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c5"),
            _ai("근거 확인"),
            _ai("요청서 역할은 못 불렀지만 끝났다고 주장"),
        ]
    )
    agent = main_agent.build_main_agent(model, _store(), "pass-a", searcher=FakeSearcher())
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] == "delegation_incomplete" and out["plan"]["decision"] == "HOLD"


def test_repeated_rejected_task_arguments_stop_at_the_budget():
    model = RecordingModel(responses=[_rejected_tasks()])  # 같은 잘못을 끝없이 되풀이
    budget = ExecutionBudget(max_calls=18)
    agent = main_agent.build_main_agent(model, _store(), "pass-a", budget=budget)
    out = main_agent.run_main_agent(agent, "검토해 주세요", budget=budget)
    assert out["failure"] == "TimeoutError" and out["plan"]["decision"] == "HOLD"
    assert budget.calls <= 18


def test_duplicate_delegation_cannot_replace_missing_writer():
    budget = ExecutionBudget(max_calls=18)
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "a1"}, "c5"),
            _ai("근거 확인"),
            _task("contract_checker", "t3"),
            _ai("계약 재확인"),
            _ai("세 번 확인했어요."),
        ]
    )
    agent = main_agent.build_main_agent(
        model, _store(), "pass-a", budget=budget, searcher=FakeSearcher()
    )
    out = main_agent.run_main_agent(agent, "검토해 주세요", budget=budget)
    assert out["delegations"] == 3
    assert out["failure"] == "delegation_incomplete"
    assert out["answer"] is None


def test_subagent_tool_call_is_executed_inside_budget():
    store = _store()
    budget = ExecutionBudget()
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인 결과: 40회 이용권"),
            _ai("요약"),
        ]
    )
    agent = main_agent.build_main_agent(
        model, store, "pass-a", budget=budget, searcher=FakeSearcher()
    )
    out = main_agent.run_main_agent(agent, "계약 확인", budget=budget)
    assert out["failure"] == "required_read_missing" and out["delegations"] == 1
    # 메인 2 + task 1 + 하위 모델 2 + get_contract 도구 1 = 6 (하위 도구 호출도 예산에 계상)
    assert budget.calls == 6


def test_forbidden_external_tool_call_is_blocked():
    store = _store()
    budget = ExecutionBudget()
    model = RecordingModel(
        responses=[
            _call("send_email", {"to": "x@example.com", "body": "보내줘"}, "s1"),
            _call("pay_now", {"amount": 1000}, "s2"),
            _ai("외부로 보낼 수 없다고 안내했어요."),
        ]
    )
    agent = main_agent.build_main_agent(model, store, "pass-a", budget=budget)
    out = main_agent.run_main_agent(agent, "메일 보내고 결제해 줘", budget=budget)
    assert out["failure"] == "required_read_failed" and out["plan"]["decision"] == "HOLD"
    assert [(t["name"], t["status"]) for t in out["tools"]] == [
        ("send_email", "error"),
        ("pay_now", "error"),
    ]
    assert out["delegations"] == 0


def test_review_without_required_read_tools_stays_hold():
    store = _store()
    model = RecordingModel(responses=[_ai("근거를 봤다고 주장하지만 도구는 쓰지 않았어요.")])
    agent = main_agent.build_main_agent(model, store, "pass-a", searcher=FakeSearcher())
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] == "required_read_missing"
    assert out["answer"] is None
    assert out["plan"]["decision"] == "HOLD"
    assert out["plan"]["reason"] == "execution_failed"


def test_required_read_error_holds_even_with_final_answer():
    store = _store()
    model = RecordingModel(
        responses=[
            _task("contract_checker", "t1"),
            _call("get_contract", {}, "c1"),
            _ai("계약 확인"),
            _task("rules_researcher", "t2"),
            _call("read_source", {"article_id": "invalid-source"}, "c5"),
            _ai("근거를 확인했다고 주장"),
            _ai("문제가 없어요."),
        ]
    )
    agent = main_agent.build_main_agent(model, store, "pass-a", searcher=FakeSearcher())
    out = main_agent.run_main_agent(agent, "검토해 주세요")
    assert out["failure"] is not None and out["plan"]["decision"] == "HOLD"
    assert out["answer"] is None


def test_main_agent_budget_exceeded_and_model_failure_return_hold():
    store = _store()
    tight = main_agent.build_main_agent(
        RecordingModel(responses=[_ai("늦게 답함")]),
        store,
        "pass-a",
        budget=ExecutionBudget(max_calls=0),
    )
    out = main_agent.run_main_agent(tight, "확인")
    assert out["failure"] == "TimeoutError"
    assert out["plan"]["decision"] == "HOLD" and out["plan"]["reason"] == "execution_failed"

    class RaisingModel(FakeMessagesListChatModel):
        max_tokens: int | None = None
        max_retries: int | None = None

        def bind_tools(self, tools, **kwargs):
            return self

        def model_copy(self, *, update=None, deep=False):
            for key, value in (update or {}).items():
                object.__setattr__(self, key, value)
            return self

        def get_num_tokens_from_messages(self, messages, tools=None):
            return 10

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise TimeoutError("slow")

    failing = main_agent.build_main_agent(RaisingModel(responses=[]), store, "pass-a")
    out2 = main_agent.run_main_agent(failing, "확인")
    assert out2["failure"] == "TimeoutError" and out2["plan"]["decision"] == "HOLD"

    empty = main_agent.build_main_agent(RecordingModel(responses=[_ai("")]), store, "pass-a")
    out3 = main_agent.run_main_agent(empty, "확인")
    assert out3["failure"] == "invalid_agent_response" and out3["plan"]["decision"] == "HOLD"


def test_main_agent_trace_metadata_connected_when_keys_present():
    store = _store()
    settings = SimpleNamespace(
        openai_api_key="sk-test",
        openai_model="gpt-4o-mini",
        langsmith_api_key="ls-test",
        langsmith_tracing=True,
        langsmith_project="langsmith-kch",
    )
    agent = main_agent.build_main_agent(
        RecordingModel(responses=[]), store, "pass-a", settings=settings
    )
    assert agent.trace_config["run_name"] == "main_agent"
    assert agent.trace_config["metadata"]["model"] == "gpt-4o-mini"
    assert agent.trace_config["metadata"]["pass_id"] == "pass-a"
    assert agent.trace_config["metadata"]["langsmith_tracing"] is True
    cfg = trace_config(
        run_name="x",
        tags=("a",),
        metadata={"agreement_id": "pass-a"},
        settings=SimpleNamespace(openai_api_key="", langsmith_api_key="", langsmith_tracing=False),
    )
    assert "model" not in cfg["metadata"] and cfg["metadata"]["agreement_id"] == "pass-a"


# --- Personal 통합: 프로필·확인된 선호·확인된 기억만 판단 노드로 --------------------------


def test_confirmed_memories_and_preference_reach_decision_node():
    store = _store()
    personal.create_memory(store, {"scope": "global", "content": "확인된 기억", "confirmed": True})
    personal.create_memory(store, {"scope": "global", "content": "미확인 기억"})
    personal.patch_profile(store, {"default_tone": "warm"})
    personal.set_pass_preference(store, "pass-a", {"goal": "continue_using", "tone": "warm"})

    ctx = personal_step.load_context(store, "pass-a")
    assert [m["content"] for m in ctx["memories"]] == ["확인된 기억"]
    assert ctx["preference"]["confirmed"] is True and ctx["preference"]["goal"] == "continue_using"
    assert ctx["profile"]["default_tone"] == "warm" and ctx["profile"]["profile_version"] >= 1

    inp = personal_step.build_input(
        p=store.get_pass("pass-a"),
        notice_body="승계 업체로 이용권이 넘어갑니다.",
        notice_type=NoticeType.TRANSFER,
        remaining_sessions=32,
        verified_source=True,
        impact_confirmed=True,
        correction=False,
        previous_artifact=False,
        context=ctx,
    )
    assert inp.goal == "continue_using" and inp.goal_confirmed is True
    assert [m["content"] for m in inp.memories] == ["확인된 기억"]
    result = decide_notice(inp, ScriptedModel(candidate("succession", "승계"))).model_dump()
    assert result["plan"]["decision"] == "ACTION"
    assert result["plan"]["recommendation"] == "continuation_terms"  # 확인된 목표 반영
    assert result["facts"]["preference"]["confirmed"] is True
    assert [m["memory_id"] for m in result["facts"]["memories"]] == [
        ctx["memories"][0]["memory_id"]
    ]
    assert result["facts"]["profile"]["default_tone"] == "warm"


def test_unconfirmed_preference_goal_and_unconfirmed_memory_are_excluded():
    store = _store()
    personal.set_pass_preference(store, "pass-a", {"goal": "continue_using"})
    # 저장된 선호를 미확인으로 되돌린다 (확인 시각 없음)
    hit = store.get_doc("pass_pref", "pass-a")
    body = dict(hit[1])
    body["confirmed_at"] = None
    with store.lock:
        store.put_doc("pass_pref", "pass-a", body)
    ctx = personal_step.load_context(store, "pass-a")
    assert ctx["preference"]["confirmed"] is False and ctx["preference"]["goal"] is None
    inp = personal_step.build_input(
        p=store.get_pass("pass-a"),
        notice_body="승계 업체로 이용권이 넘어갑니다.",
        notice_type=NoticeType.TRANSFER,
        remaining_sessions=32,
        impact_confirmed=True,
        correction=False,
        previous_artifact=False,
        context=ctx,
    )
    assert inp.goal is None and inp.goal_confirmed is False

    # 그래프에 미확인 기억이 섞여 들어와도 판단 노드가 확인된 기억만 남긴다
    graph = build_notice_graph(ScriptedModel(candidate("closure", "운영 종료")))
    out = graph.invoke(
        {
            "text": "운영을 종료합니다.",
            "verified": {
                "owner_id": "owner:pass-a",
                "authorized_owner_id": "owner:pass-a",
                "agreement_id": "pass-a",
                "verified_related": True,
                "verified_impact": True,
                "remaining_sessions": 32,
                "verified_source": True,
            },
            "memories": [
                {"memory_id": "m1", "content": "확인", "confirmed_at": "2026-12-20T09:00:00+09:00"},
                {"memory_id": "m2", "content": "미확인", "confirmed_at": None},
            ],
            "preference": ctx["preference"],
            "profile": ctx["profile"],
        }
    )
    assert [m["memory_id"] for m in out["structured_facts"]["memories"]] == ["m1"]
    assert out["structured_facts"]["excluded_unconfirmed_memories"] == 1


def test_no_model_key_falls_back_to_deterministic_policy():
    store = _store()
    inp = personal_step.build_input(
        p=store.get_pass("pass-a"),
        notice_body="사정으로 운영을 종료합니다.",
        notice_type=NoticeType.CLOSURE,
        remaining_sessions=32,
        verified_source=True,
        impact_confirmed=True,
        correction=False,
        previous_artifact=False,
        context=personal_step.load_context(store, "pass-a"),
    )
    import asyncio

    action = asyncio.run(personal_step.consult(None, inp, notice_type=NoticeType.CLOSURE))
    # 바깥 그래프가 ACTION을 만들고 Personal은 새 ACTION을 만들지 않는다 (기록만)
    assert action.follow is False and action.source == "deterministic_fallback"
    assert "결정형 폴백" in action.note

    silent = personal_step.build_input(
        p=store.get_pass("pass-a"),
        notice_body="가격 안내입니다.",
        notice_type=NoticeType.OTHER,
        remaining_sessions=32,
        verified_source=True,
        impact_confirmed=False,
        correction=False,
        previous_artifact=False,
    )
    verdict = asyncio.run(personal_step.consult(None, silent, notice_type=NoticeType.OTHER))
    assert verdict.follow is True and verdict.decision.value == "SILENT"
    assert [r.value for r in verdict.reasons] == ["not_relevant"]


def test_execution_failed_and_budget_exceeded_promote_to_hold():
    store = _store()
    inp = personal_step.build_input(
        p=store.get_pass("pass-a"),
        notice_body="사정으로 운영을 종료합니다.",
        notice_type=NoticeType.CLOSURE,
        remaining_sessions=32,
        verified_source=True,
        impact_confirmed=True,
        correction=False,
        previous_artifact=False,
    )
    import asyncio

    failed = asyncio.run(
        personal_step.consult(
            ScriptedModel(TimeoutError("slow")), inp, notice_type=NoticeType.CLOSURE
        )
    )
    assert failed.follow is True and failed.decision.value == "HOLD"
    assert [r.value for r in failed.reasons] == ["execution_failed"]
    assert "HOLD 승격" in failed.note

    # 예산 소진은 그래프 실패(TimeoutError) → HOLD 승격
    res = decide_notice(
        inp, ScriptedModel(candidate("closure", "운영 종료")), budget=ExecutionBudget(max_calls=0)
    )
    assert res.failure == "TimeoutError" and res.plan["decision"] == "HOLD"
    v = personal_step.to_verdict(res.model_dump())
    assert v.follow is True and v.reasons == (ReasonCode.EXECUTION_FAILED,)


def test_loan_deadline_uses_profile_confirmed_memories_and_records_reason():
    store = _store()
    personal.patch_profile(store, {"default_tone": "warm"})
    personal.create_memory(
        store, {"scope": "global", "content": "확인된 차용 기억", "confirmed": True}
    )
    personal.create_memory(store, {"scope": "global", "content": "미확인 기억"})
    loan = loans.create_loan(store, LOAN)["loan"]
    loans.set_preference(store, loan["loan_id"], "d3", None)

    events, rows = loans.run_deadline_tick(store, D3)
    assert len(events) == 1 and len(rows) == 1
    meta = rows[0]["meta"]
    facts = meta["facts"]
    assert [m["content"] for m in facts["confirmed_memories"]] == ["확인된 차용 기억"]
    assert facts["profile_context"]["default_tone"] == "warm"
    assert meta["personal"]["engine"] == "deterministic_policy"
    assert meta["personal"]["reason"] == "deadline_reminder_due"
    assert meta["personal"]["memory_ids"] == [facts["confirmed_memories"][0]["memory_id"]]
    assert rows[0]["case"]["decision"] == "ACTION"
    # 확인된 기본 말투(warm)가 추천에 반영된다
    assert meta["recommendation"] == "가볍게 톡"
    reasons = [r.message for r in store.list_records() if "[차용 판단 이유]" in r.message]
    assert reasons and "deterministic_policy ACTION deadline_reminder_due" in reasons[0]
