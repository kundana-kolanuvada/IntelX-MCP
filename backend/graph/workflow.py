"""LangGraph state, agent interface types, and supervisor workflow."""

from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from agents.supervisor import supervisor_node
from langchain_core.runnables import RunnableConfig
from agents.search_agent import search_agent
from agents.reader_agent import reader_agent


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



async def search_agent_node(
    state: ResearchState,
    config: RunnableConfig,
) -> dict:
    agent_input = _agent_input(state, "search")

    mcp_client = config.get("configurable", {}).get("mcp_client")

    if mcp_client is None:
        return {
            "output": {
                "status": "error",
                "content": "",
                "data": {},
                "error": "ArXiv MCP client was not provided.",
            }
        }

    result = await search_agent(agent_input, mcp_client)

    return {"output": result}



def reader_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "read")
    context = agent_input.get("context", {})

    extracted_text = context.get("extracted_text", "")
    filename = context.get("filename", "")

    if not extracted_text or not filename:
        return {
            "output": {
                "status": "error",
                "content": "",
                "data": {},
                "error": "Extracted PDF text and filename are required.",
            }
        }

    try:
        result = reader_agent(extracted_text, filename)

        return {
            "output": {
                "status": "ok",
                "content": result["content"],
                "data": result,
                "error": None,
            }
        }

    except (ValueError, TypeError) as exc:
        return {
            "output": {
                "status": "error",
                "content": "",
                "data": {},
                "error": str(exc),
            }
        }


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
