
from typing import Any

from openai import OpenAI
from config import GROQ_API_KEY, GROQ_MODEL
from vector_store import retrieve_relevant_chunks


def notes_agent(agent_input: dict[str, Any]) -> dict[str, Any]:
    """Generate structured research notes from indexed PDF documents."""

    query = agent_input.get("query", "").strip()
    document_ids = agent_input.get("document_ids", [])
    comparison_summary = agent_input.get("context", {}).get("comparison_summary", "")
    if len(comparison_summary) > 2500:
        comparison_summary = comparison_summary[:2500] + "…"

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

    is_literature_review = "literature review" in query.casefold()
    if is_literature_review:
        system_prompt = (
            "You are an academic literature-review writer. Use only the supplied full-text "
            "evidence and comparison summary. Return a clear Markdown document with no tables. "
            "Use this section order: # Literature Review: [topic]; ## 1. Introduction; "
            "## 2. Paper Summaries; ## 3. Cross-Paper Synthesis; "
            "## 4. Methodological Differences; ## 5. Limitations and Research Gaps; "
            "## 6. Future Directions; and ## 7. Conclusion. Under Paper Summaries, include "
            "every supplied paper separately. Give each one a numbered ### heading using its "
            "title or source filename, followed by these exact bold labels on separate lines: "
            "**Research Question**, **Methodology**, **Key Findings**, and **Limitations**. "
            "Use concise bullets under Methodology, Key Findings, and Limitations when helpful. "
            "If a detail is not supported by the retrieved text, write 'Not reported in the "
            "retrieved text' instead of guessing. Compare the papers directly in the synthesis "
            "and methods sections. Use inline source markers with the exact supplied filename "
            "and page number, such as [paper.pdf, p. 3]. Do not invent evidence or sources."
        )
    else:
        system_prompt = (
            "You are a research notes assistant. Create clear, well-organized notes using only "
            "the supplied document text. Include headings, important concepts, key points, and "
            "a short summary. Do not invent information."
        )

    try:
        for document_id in document_ids:
            chunks = retrieve_relevant_chunks(
                document_id=document_id,
                question=query,
                n_results=3,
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
                    "content": system_prompt,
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
            max_tokens=1800,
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
