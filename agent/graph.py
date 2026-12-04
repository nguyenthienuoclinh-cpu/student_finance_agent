from langgraph.graph import StateGraph, START, END
from agent.state import AgentState
from agent import nodes, react_agent
from agent.compose import compose_answer

VERSION = "v2"
GRAPH_RECURSION_LIMIT = 25
_GRAPH = None


def agent_node(state):
    return react_agent.run_agent(state)          # 호출 시점에 찾으므로 테스트에서 교체 가능


def compose_node(state):
    return {"answer": compose_answer(state), "trace": list(state.get("trace") or []) + ["compose: 결과 종합"]}


def build_graph(force=False):
    """노드 이름은 상태 키(ask, finance 등)와 겹치면 안 된다."""
    global _GRAPH
    if _GRAPH is not None and not force:
        return _GRAPH
    g = StateGraph(AgentState)
    g.add_node("understand_input", nodes.understand_node)
    g.add_node("ask_user", nodes.ask_node)
    g.add_node("analyze", nodes.finance_node)
    g.add_node("auto_tools", nodes.auto_tools_node)
    g.add_node("react_agent", agent_node)
    g.add_node("compose", compose_node)

    g.add_edge(START, "understand_input")
    g.add_conditional_edges(
        "understand_input",
        nodes.route_after_understand,
        {"ask": "ask_user", "finance": "analyze", "agent": "react_agent"},
    )
    g.add_conditional_edges(
        "analyze",
        nodes.route_after_finance,
        {"ask": "ask_user", "auto_tools": "auto_tools", "agent": "react_agent", "compose": "compose"},
    )
    g.add_edge("auto_tools", "compose")
    g.add_edge("react_agent", "compose")
    g.add_edge("compose", END)
    g.add_edge("ask_user", END)
    _GRAPH = g.compile()
    return _GRAPH


def chat(user_input, session=None):
    """한 턴 실행. session에 사용자 정보를 이어 두어 되묻기 답변을 합친다(메모리에만 보관).
    반환: (답변, 전체 상태, session)"""
    session = session if session is not None else {}
    state = {
        "user_input": user_input,
        "profile": dict(session.get("profile") or {}),
        "intent": session.get("intent"),
    }
    out = build_graph().invoke(state, config={"recursion_limit": GRAPH_RECURSION_LIMIT})
    session["profile"] = out.get("profile") or {}
    session["intent"] = out.get("intent") if out.get("ask") else None     # 되묻는 중일 때만 의도를 이어받음
    return out.get("answer", ""), out, session
