
"""Search Agent for retrieving research papers through the ArXiv MCP client."""

from typing import Any


async def search_agent(agent_input: dict[str, Any], mcp_client) -> dict:
    """
    Search for research papers using the existing ArXiv MCP client.

    Args:
        agent_input: Input containing query and optional context.
        mcp_client: Shared ArxivMCPClient instance.

    Returns:
        Standard AgentOutput dictionary.
    """

    query = agent_input.get("query", "").strip()
    context = agent_input.get("context", {})

    if not query:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "Search query cannot be empty.",
        }

    try:
        offset = context.get("offset", 0)
        page_size = context.get("page_size", 25)

        result = await mcp_client.search_papers(
            query=query,
            offset=offset,
            page_size=page_size,
        )

        papers = result.get("papers", [])

        if not papers:
            return {
                "status": "ok",
                "content": "No research papers were found for this query.",
                "data": result,
                "error": None,
            }

        content = "\n\n".join(
            [
                f"Title: {paper.get('title', 'N/A')}\n"
                f"Authors: {', '.join(paper.get('authors', []))}\n"
                f"Abstract: {paper.get('abstract', 'N/A')}\n"
                f"Published: {paper.get('published', 'N/A')}\n"
                f"URL: {paper.get('url', 'N/A')}"
                for paper in papers
            ]
        )

        return {
            "status": "ok",
            "content": content,
            "data": result,
            "error": None,
        }

    except Exception as exc:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": f"Search failed: {str(exc)}",
        }
