from langgraph.graph import StateGraph, START, END
from agent.state import AgentState, SEARCH_FIELDS
from agent import nodes, react_agent
from agent.compose import compose_answer

VERSION = "v3"
GRAPH_RECURSION_LIMIT = 25
_GRAPH = None


def agent_node(state):
    return react_agent.run_agent(state)          # 호출 시점에 찾으므로 테스트에서 교체 가능


def compose_node(state):
    return {
        "answer": compose_answer(state),
        "pending_ask": False,
        "trace": list(state.get("trace") or []) + ["compose: 결과 종합"],
    }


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
    """한 턴 실행.
    - finance_profile: 세션 전체에서 유지(수입·지출·잔액·고정지출·위험도·부족액)
    - 조회 조건(region, job_keyword, work_days 등): 되묻기 진행 중일 때만 이어받고, 새 질문이면 초기화
    반환: (답변, 전체 상태, session)"""
    session = session if session is not None else {}
    finance_profile = dict(session.get("finance_profile") or {})
    was_asking = bool(session.get("pending_ask"))
    prev_profile = dict(session.get("profile") or {}) if was_asking else dict(finance_profile)
    prev_intent = session.get("intent") if was_asking else None

    state = {
        "user_input": user_input,
        "finance_profile": finance_profile,
        "profile": prev_profile,
        "intent": prev_intent,
    }
    out = build_graph().invoke(state, config={"recursion_limit": GRAPH_RECURSION_LIMIT})

    new_fp = dict(out.get("finance_profile") or finance_profile)
    session["finance_profile"] = new_fp
    if out.get("ask"):
        session["pending_ask"] = True
        session["intent"] = out.get("intent")
        session["profile"] = dict(out.get("profile") or {})
    else:
        session["pending_ask"] = False
        session["intent"] = None
        # 턴이 종료되면 다음 턴으로 검색 조건이 번지지 않도록 재무 프로필만 남긴다
        clean_profile = {k: v for k, v in new_fp.items() if k not in SEARCH_FIELDS}
        session["profile"] = clean_profile
    return out.get("answer", ""), out, session
