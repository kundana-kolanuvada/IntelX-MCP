"""LangGraph state, agent interface types, and supervisor workflow."""

from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from agents.supervisor import supervisor_node
from langchain_core.runnables import RunnableConfig
from agents.search_agent import search_agent
from agents.compare_agent import compare_agent
from agents.notes_agent import notes_agent
from retriever import answer_question
from starlette.concurrency import run_in_threadpool


AgentTask = Literal["search", "read", "compare", "notes"]
AgentStatus = Literal["ok", "error"]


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



async def reader_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "read")
    document_ids = agent_input["document_ids"]
    if not document_ids:
        return {
            "output": {
                "status": "error",
                "content": "",
                "data": {},
                "error": "Upload a paper before asking questions about it.",
            }
        }

    result = await run_in_threadpool(
        answer_question,
        document_ids[0],
        agent_input["query"],
    )
    return {
        "output": {
            "status": "ok",
            "content": result["answer"],
            "data": {},
            "error": None,
        }
    }


def compare_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "compare")
    return {"output": compare_agent(agent_input)}


def notes_agent_node(state: ResearchState) -> dict:
    agent_input = _agent_input(state, "notes")
    return {"output": notes_agent(agent_input)}


def build_supervisor_graph():
    """Build the graph used by the search and chat API endpoints."""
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
