"""LangGraph state, agent interface types, and supervisor workflow."""

from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from agents.supervisor import supervisor_node


AgentTask = Literal["search", "read", "compare", "notes"]
AgentStatus = Literal["ok", "error", "not_implemented"]


class AgentInput(TypedDict):
    """Input passed to every specialized agent node."""

    task: AgentTask
    query: str
    document_ids: list[str]
    context: dict[str, Any]


class AgentOutput(TypedDict):
    """Output returned by every specialized agent node."""

    status: AgentStatus
    content: str
    data: dict[str, Any]
    error: str | None


AgentFunction = Callable[[AgentInput], AgentOutput]


class ResearchState(TypedDict, total=False):
    """State shared by the supervisor and specialized agent nodes."""

    query: str
    document_ids: list[str]
    context: dict[str, Any]
    task: AgentTask
    route: AgentTask
    output: AgentOutput
    error: str | None


def _route_request(state: ResearchState) -> AgentTask:
    return state["route"]


def _agent_input(state: ResearchState, task: AgentTask) -> AgentInput:
    return {
        "task": task,
        "query": state.get("query", ""),
        "document_ids": state.get("document_ids", []),
        "context": state.get("context", {}),
    }


def _placeholder_output(task: AgentTask) -> AgentOutput:
    """Return the shared shape until the corresponding agent is connected."""
    return {
        "status": "not_implemented",
        "content": "",
        "data": {},
        "error": f"The {task} agent has not been connected yet.",
    }


def search_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "search")
    # Person 2: call the Search agent with agent_input and return AgentOutput.
    return {"output": _placeholder_output(agent_input["task"])}


def reader_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "read")
    # Person 2: call the Reader agent with agent_input and return AgentOutput.
    return {"output": _placeholder_output(agent_input["task"])}


def compare_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "compare")
    # Person 3: call the Compare agent with agent_input and return AgentOutput.
    return {"output": _placeholder_output(agent_input["task"])}


def notes_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "notes")
    # Person 3: call the Notes agent with agent_input and return AgentOutput.
    return {"output": _placeholder_output(agent_input["task"])}


def build_supervisor_graph():
    """Build the routing graph; the chat endpoint is integrated separately."""
    workflow = StateGraph(ResearchState)
    workflow.add_node("supervisor", supervisor_node)
    workflow.add_node("search_agent", search_agent_node)
    workflow.add_node("reader_agent", reader_agent_node)
    workflow.add_node("compare_agent", compare_agent_node)
    workflow.add_node("notes_agent", notes_agent_node)

    workflow.add_edge(START, "supervisor")
    workflow.add_conditional_edges(
        "supervisor",
        _route_request,
        {
            "search": "search_agent",
            "read": "reader_agent",
            "compare": "compare_agent",
            "notes": "notes_agent",
        },
    )
    for node_name in ("search_agent", "reader_agent", "compare_agent", "notes_agent"):
        workflow.add_edge(node_name, END)

    return workflow.compile()


research_graph = build_supervisor_graph()
