
from typing import Any

from openai import OpenAI
from config import GROQ_API_KEY, GROQ_MODEL
from vector_store import retrieve_relevant_chunks


def compare_agent(agent_input: dict[str, Any]) -> dict[str, Any]:
    """Compare information retrieved from two or more indexed PDF documents."""

    query = agent_input.get("query", "").strip()
    document_ids = agent_input.get("document_ids", [])

    if not query:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "Please provide a comparison question.",
        }

    if len(document_ids) < 2:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "At least two document IDs are required for comparison.",
        }

    if not GROQ_API_KEY:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "GROQ_API_KEY is not configured.",
        }

    document_context = []
    sources = []

    try:
        for document_id in document_ids:
            chunks = retrieve_relevant_chunks(
                document_id=document_id,
                question=query,
                n_results=5,
            )

            if not chunks:
                continue

            filename = chunks[0]["filename"]

            text = "\n\n".join(
                f"Page {chunk['page']}: {chunk['text']}"
                for chunk in chunks
            )

            document_context.append(
                f"Document: {filename}\n{text}"
            )

            sources.append({
                "document_id": document_id,
                "filename": filename,
                "pages": sorted({chunk["page"] for chunk in chunks}),
            })

        if len(document_context) < 2:
            return {
                "status": "error",
                "content": "",
                "data": {"sources": sources},
                "error": "Could not retrieve text from at least two documents.",
            }

        client = OpenAI(
            api_key=GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1",
        )

        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a research comparison assistant. "
                        "Compare the supplied documents based only on "
                        "their provided text. Explain similarities, "
                        "differences, key findings, and important "
                        "observations. Do not invent information."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Comparison request: {query}\n\n"
                        + "\n\n".join(document_context)
                    ),
                },
            ],
            temperature=0.2,
        )

        comparison = response.choices[0].message.content or ""

        return {
            "status": "ok",
            "content": comparison,
            "data": {"sources": sources},
            "error": None,
        }

    except Exception as exc:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": f"Comparison failed: {exc}",
        }
