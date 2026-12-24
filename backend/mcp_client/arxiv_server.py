from threading import Lock

import arxiv
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("arxiv-search")
arxiv_client = arxiv.Client(
    page_size=100,
    num_retries=2,
    delay_seconds=3,
)
arxiv_request_lock = Lock()


@mcp.tool()
def search_papers(query: str, offset: int = 0, page_size: int = 25) -> dict:
    """Return one page of ArXiv search results and whether more are available."""

    if not query.strip():
        return {
            "query": query,
            "papers": [],
            "offset": offset,
            "page_size": page_size,
            "has_more": False,
        }

    offset = max(0, offset)
    page_size = max(1, min(page_size, 50))

    search = arxiv.Search(
        query=query,
        max_results=offset + page_size + 1,
        sort_by=arxiv.SortCriterion.Relevance
    )

    results = []

    with arxiv_request_lock:
        for result in arxiv_client.results(search, offset=offset):
            results.append({
                "id": result.entry_id,
                "title": result.title,
                "authors": [author.name for author in result.authors],
                "abstract": result.summary,
                "published": result.published.isoformat(),
                "url": result.entry_id,
                "pdf_url": result.pdf_url,
            })

    has_more = len(results) > page_size

    return {
        "query": query,
        "papers": results[:page_size],
        "offset": offset,
        "page_size": page_size,
        "has_more": has_more,
    }


if __name__ == "__main__":
    mcp.run()
