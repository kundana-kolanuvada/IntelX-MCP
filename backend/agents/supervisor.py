"""Request classification and routing decision for the research workflow."""

import json
import logging

from openai import OpenAI, OpenAIError

from config import GROQ_API_KEY, GROQ_MODEL


logger = logging.getLogger(__name__)
_client: OpenAI | None = None
VALID_TASKS = {"search", "read", "compare", "notes"}


def _get_client() -> OpenAI | None:
    """Create the shared Groq client when an API key is configured."""
    global _client
    if not GROQ_API_KEY:
        return None
    if _client is None:
        _client = OpenAI(
            api_key=GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1",
        )
    return _client


def close_supervisor_client() -> None:
    """Close the shared Groq client during backend shutdown."""
    global _client
    if _client is not None:
        _client.close()
        _client = None


def _classify_with_llm(query: str) -> str | None:
    """Ask the configured LLM to choose one of the supported agent routes."""
    client = _get_client()
    if client is None:
        return None

    completion_options = {"max_completion_tokens": 64}
    if GROQ_MODEL.startswith("openai/gpt-oss-"):
        completion_options["extra_body"] = {
            "reasoning_effort": "low",
            "include_reasoning": False,
        }

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Classify the user's research request for a multi-agent "
                        "research assistant. Return only a JSON object with a "
                        "single key 'route'. The route must be exactly one of: "
                        "search, read, compare, notes. Use search to find papers "
                        "from ArXiv; read to answer questions about uploaded papers; "
                        "compare to compare multiple uploaded papers; notes to "
                        "create or organize notes from uploaded papers."
                    ),
                },
                {"role": "user", "content": query},
            ],
            temperature=0,
            **completion_options,
        )
        content = response.choices[0].message.content if response.choices else None
        route = json.loads(content or "{}").get("route")
        if isinstance(route, str) and route.strip().lower() in VALID_TASKS:
            return route.strip().lower()
    except (OpenAIError, ValueError, TypeError, IndexError) as exc:
        logger.warning("Supervisor LLM routing failed; using keyword routing: %s", exc)

    return None


def _infer_task(query: str) -> str:
    """Fallback route when the LLM is unavailable or returns invalid output."""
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
    route = (
        requested_task
        if requested_task in VALID_TASKS
        else _classify_with_llm(query) or _infer_task(query)
    )
    return {"route": route, "error": None}
