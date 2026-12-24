
from typing import Any

from openai import OpenAI
from config import GROQ_API_KEY, GROQ_MODEL
from vector_store import retrieve_relevant_chunks


def notes_agent(agent_input: dict[str, Any]) -> dict[str, Any]:
    """Generate structured research notes from indexed PDF documents."""

    query = agent_input.get("query", "").strip()
    document_ids = agent_input.get("document_ids", [])
    comparison_summary = agent_input.get("context", {}).get("comparison_summary", "")

    if not query:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "Please provide a topic for generating notes.",
        }

    if not document_ids:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": "At least one document ID is required.",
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

        if not document_context:
            return {
                "status": "error",
                "content": "",
                "data": {"sources": sources},
                "error": "No relevant text was found in the selected documents.",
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
                        "You are a research synthesis assistant. Create clear, well-organized "
                        "research notes or a literature-review draft as requested, using only "
                        "the supplied document text and comparison summary. For a literature "
                        "review, include an overview, cross-paper synthesis, differences, "
                        "limitations or gaps, and a conclusion. Cite claims with the supplied "
                        "document filename and page number, for example [paper.pdf, p. 3]. "
                        "Do not invent facts or citation details."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Generate research notes about: {query}\n\n"
                        + (f"Comparison across the selected papers:\n{comparison_summary}\n\n" if comparison_summary else "")
                        + "\n\n".join(document_context)
                    ),
                },
            ],
            temperature=0.2,
        )

        notes = response.choices[0].message.content or ""

        return {
            "status": "ok",
            "content": notes,
            "data": {"sources": sources},
            "error": None,
        }

    except Exception as exc:
        return {
            "status": "error",
            "content": "",
            "data": {},
            "error": f"Notes generation failed: {exc}",
        }
