"""세팅 확인용 샘플 그래프.

LLM 없이 규칙만으로 ACTION / SILENT / HOLD 분기와 체크포인트를 보여준다.
실제 판단 로직(검색 근거 기반)은 app/graph 아래에 새로 작성하고 이 파일은 지워도 된다.
"""

from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

Decision = Literal["ACTION", "SILENT", "HOLD"]


class EventState(TypedDict, total=False):
    user_id: str
    event_id: str
    version: int
    content: str
    already_done: bool
    seen_versions: list[int]
    # 아래 세 값은 "이번 실행"의 결과다. 체크포인트에 이전 실행 값이 남으므로
    # 실행마다 반드시 다시 써야 한다 (안 쓰면 이전 판단이 그대로 재사용됨).
    is_duplicate: bool
    decision: Decision
    reason: str


def dedupe(state: EventState) -> EventState:
    seen = state.get("seen_versions", [])
    if state["version"] in seen or (seen and state["version"] < max(seen)):
        return {
            "is_duplicate": True,
            "decision": "SILENT",
            "reason": "이미 처리했거나 이전 버전의 사건",
        }
    return {"is_duplicate": False, "seen_versions": [*seen, state["version"]]}


def decide(state: EventState) -> EventState:
    if not state.get("content", "").strip():
        return {"decision": "HOLD", "reason": "원문에서 근거를 확인할 수 없음"}
    if state.get("already_done"):
        return {"decision": "SILENT", "reason": "사용자가 이미 완료해 추가 조치 없음"}
    return {"decision": "ACTION", "reason": "근거가 있고 사용자에게 할 일이 있음"}


def route_after_dedupe(state: EventState) -> Literal["decide", "__end__"]:
    # 남아 있을 수 있는 decision이 아니라, 이번 실행에서 dedupe가 쓴 값으로 분기한다
    return END if state["is_duplicate"] else "decide"


def build_graph(checkpointer=None):
    g = StateGraph(EventState)
    g.add_node("dedupe", dedupe)
    g.add_node("decide", decide)
    g.add_edge(START, "dedupe")
    g.add_conditional_edges("dedupe", route_after_dedupe)
    g.add_edge("decide", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())
