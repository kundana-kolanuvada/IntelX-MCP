"""Request classification and routing decision for the research workflow."""


def _infer_task(query: str) -> str:
    """Route requests with simple rules until an LLM supervisor is connected."""
    normalized = query.casefold()

    if any(term in normalized for term in ("compare", "comparison", "contrast", "difference")):
        return "compare"
    if any(term in normalized for term in ("note", "save", "takeaway", "action item")):
        return "notes"
    if any(term in normalized for term in ("search", "find papers", "arxiv", "look up papers")):
        return "search"
    return "read"


def supervisor_node(state: dict) -> dict:
    """Choose which specialized agent should handle the user's request."""
    query = state.get("query", "").strip()
    requested_task = state.get("task")
    valid_tasks = {"search", "read", "compare", "notes"}
    route = requested_task if requested_task in valid_tasks else _infer_task(query)
    return {"route": route, "error": None}
