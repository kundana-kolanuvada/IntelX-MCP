from contextlib import asynccontextmanager
from typing import List
from pathlib import Path
from uuid import uuid4

import pymupdf
from openai import OpenAI
from agents.reader_agent import reader_agent
from fastapi import BackgroundTasks, FastAPI, Query, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from config import GROQ_API_KEY, GROQ_MODEL

from retriever import (
    LLMConfigurationError,
    LLMServiceError,
    close_llm_client,
)
from mcp_client.mcp_client import ArxivMCPClient
from vector_store import index_document_pages
from graph.workflow import research_graph
from agents.supervisor import close_supervisor_client


class Paper(BaseModel):
    id: str
    title: str
    authors: List[str]
    abstract: str
    published: str
    url: str


class SearchResponse(BaseModel):
    query: str
    papers: List[Paper]
    offset: int
    page_size: int
    has_more: bool


class ChatRequest(BaseModel):
    document_id: str | None = Field(default=None, min_length=1, max_length=100)
    document_ids: List[str] = Field(default_factory=list, max_length=10)
    question: str = Field(min_length=1, max_length=2000)
    task: str | None = None
    context: dict = Field(default_factory=dict)

class CompareRequest(BaseModel):
    document_ids: List[str] = Field(min_length=2, max_length=5)
    question: str = Field(
        default="Compare the methodology, datasets, results, and limitations of the uploaded research papers.",
        max_length=2000,
    )


class LiteraturePaper(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=1000)
    authors: List[str] = Field(default_factory=list, max_length=50)
    abstract: str = Field(min_length=1, max_length=12000)
    published: str = Field(default="", max_length=100)
    url: str = Field(default="", max_length=1000)


class TopicLiteratureReviewRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    papers: List[LiteraturePaper] = Field(min_length=2, max_length=5)


mcp_client = ArxivMCPClient()

# Module 2: PDF Upload Configuration

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DOCUMENT_STATUS: dict[str, dict] = {}
DOCUMENT_TEXT: dict[str, str] = {}


def process_uploaded_pdf(document_id: str, file_path: Path, filename: str) -> None:
    """Extract, analyze, and index a saved PDF after the upload response."""
    try:
        with pymupdf.open(file_path) as pdf_document:
            page_count = len(pdf_document)
            if page_count == 0:
                raise ValueError("PDF contains no pages.")
            page_texts = [page.get_text("text") for page in pdf_document]

        extracted_text = "\n\n".join(page_texts)
        DOCUMENT_TEXT[document_id] = extracted_text

        reader_result = reader_agent(extracted_text, filename)
        indexed_chunks = index_document_pages(document_id, filename, page_texts)

        DOCUMENT_STATUS[document_id] = {
            "status": "ready",
            "filename": filename,
            "page_count": page_count,
            "indexed_chunks": indexed_chunks,
            "reader_result": {
                "filename": reader_result["filename"],
                "word_count": reader_result["word_count"],
                "character_count": reader_result["character_count"],
                "paragraph_count": reader_result["paragraph_count"],
                "status": reader_result["status"],
            },
        }
    except Exception as exc:
        DOCUMENT_STATUS[document_id] = {
            "status": "failed",
            "filename": filename,
            "detail": str(exc) or "The PDF could not be processed.",
        }


@asynccontextmanager
async def lifespan(app: FastAPI):
    await mcp_client.connect()
    try:
        yield
    finally:
        close_llm_client()
        close_supervisor_client()
        await mcp_client.close()


app = FastAPI(
    title="IntelX API",
    description="Backend API for IntelX Research Assistant",
    version="1.0.0",
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "message": "IntelX Backend is running"
    }


@app.get("/api/search", response_model=SearchResponse)
async def search_papers(
    q: str = Query(
        ...,
        min_length=2,
        max_length=200,
        description="Research paper search query"
    ),
    offset: int = Query(0, ge=0),
    page_size: int = Query(25, ge=1, le=50),
):
    q = q.strip()

    if not q:
        raise HTTPException(
            status_code=400,
            detail="Search query cannot be empty"
        )

    try:
        result = await research_graph.ainvoke(
            {
                "query": q,
                "document_ids": [],
                "context": {
                    "offset": offset,
                    "page_size": page_size,
                },
                "task": "search",
            },
            config={"configurable": {"mcp_client": mcp_client}},
        )
        output = result.get("output", {})
        if output.get("status") != "ok":
            raise HTTPException(
                status_code=502,
                detail=output.get("error") or "ArXiv search could not be completed.",
            )

        return output.get("data", {})

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Supervisor search failed: {str(exc)}",
        ) from exc


# Module 2: PDF Upload and Text Extraction

@app.post("/api/upload", status_code=202)
async def upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):

    # 1. Check file extension
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are allowed"
        )

    # Stream the file to disk so larger, multi-page papers do not need to fit in memory.
    first_chunk = await file.read(1024 * 1024)
    if not first_chunk:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty"
        )

    # 3. Check PDF file signature
    if not first_chunk.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file"
        )

    # Save the original PDF first; extraction and embedding run after we respond.
    document_id = str(uuid4())
    saved_filename = f"{document_id}.pdf"
    file_path = UPLOAD_DIR / saved_filename
    try:
        with file_path.open("wb") as saved_file:
            saved_file.write(first_chunk)
            while chunk := await file.read(1024 * 1024):
                saved_file.write(chunk)
    except OSError as e:
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail="Could not save the uploaded PDF.",
        ) from e

    DOCUMENT_STATUS[document_id] = {
        "status": "processing",
        "filename": file.filename,
    }
    background_tasks.add_task(
        process_uploaded_pdf,
        document_id,
        file_path,
        file.filename,
    )

    return {
        "message": "PDF accepted. Processing has started.",
        "document_id": document_id,
        "filename": file.filename,
        "status": "processing",
    }


@app.get("/api/documents/{document_id}/status")
def get_document_status(document_id: str):
    document_status = DOCUMENT_STATUS.get(document_id)
    if document_status is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    return {
        "document_id": document_id,
        **document_status,
    }


@app.post("/api/chat")
async def chat_with_paper(request: ChatRequest):
    document_ids = list(dict.fromkeys(
        ([request.document_id] if request.document_id else []) + request.document_ids
    ))

    for document_id in document_ids:
        document = DOCUMENT_STATUS.get(document_id)
        if document is None:
            raise HTTPException(
                status_code=404,
                detail=f"Uploaded paper '{document_id}' was not found. Please upload it again.",
            )
        if document["status"] == "processing":
            raise HTTPException(
                status_code=409,
                detail="A selected paper is still being prepared. Try again shortly.",
            )
        if document["status"] == "failed":
            raise HTTPException(
                status_code=422,
                detail="A selected paper could not be processed. Please upload it again.",
            )

    try:
        result = await research_graph.ainvoke(
            {
                "query": request.question,
                "document_ids": document_ids,
                "context": request.context,
                "task": request.task,
            },
            config={"configurable": {"mcp_client": mcp_client}},
        )
        output = result.get("output", {})
        if output.get("status") != "ok":
            raise HTTPException(
                status_code=422,
                detail=output.get("error") or "The selected agent could not complete the request.",
            )
        return {
            "answer": output.get("content", ""),
            "data": output.get("data", {}),
        }
    except HTTPException:
        raise
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/compare")
async def compare_uploaded_papers(request: CompareRequest):
    document_ids = list(dict.fromkeys(request.document_ids))

    if len(document_ids) < 2:
        raise HTTPException(
            status_code=422,
            detail="At least two different document IDs are required.",
        )

    for document_id in document_ids:
        document = DOCUMENT_STATUS.get(document_id)

        if document is None:
            raise HTTPException(
                status_code=404,
                detail=f"Document '{document_id}' was not found.",
            )

        if document["status"] == "processing":
            raise HTTPException(
                status_code=409,
                detail="A selected paper is still being processed.",
            )

        if document["status"] == "failed":
            raise HTTPException(
                status_code=422,
                detail="A selected paper could not be processed.",
            )

    try:
        result = await research_graph.ainvoke(
            {
                "query": request.question,
                "document_ids": document_ids,
                "context": {},
                "task": "compare",
            },
            config={"configurable": {"mcp_client": mcp_client}},
        )

        output = result.get("output", {})

        if output.get("status") != "ok":
            raise HTTPException(
                status_code=422,
                detail=output.get("error") or "Paper comparison failed.",
            )

        return {
            "status": "ok",
            "comparison": output.get("content", ""),
            "data": output.get("data", {}),
        }

    except HTTPException:
        raise
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Paper comparison failed: {str(exc)}",
        ) from exc


@app.post("/api/literature-review/topic")
async def generate_topic_literature_review(request: TopicLiteratureReviewRequest):
    """Compare selected arXiv search results and draft a cited abstract-based review."""
    if not GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="GROQ_API_KEY is not configured.")

    papers = request.papers
    paper_context = "\n\n".join(
        f"Paper [{index}]:\n"
        f"Title: {paper.title}\n"
        f"Authors: {', '.join(paper.authors) or 'Not listed'}\n"
        f"Year: {paper.published[:4] or 'Not listed'}\n"
        f"Abstract: {paper.abstract}"
        for index, paper in enumerate(papers, start=1)
    )

    try:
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
                        "Write a concise, comparative literature review using only the supplied "
                        "paper titles and abstracts. Compare methods and findings where the "
                        "abstracts support it, identify limitations and research gaps, and do "
                        "not invent details. Cite supplied papers inline only as [1], [2], etc. "
                        "Use headings for Overview, Comparative Findings, Research Gaps, and "
                        "Conclusion. State that evidence is abstract-level when relevant."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Review topic: {request.topic}\n\nSelected papers:\n{paper_context}",
                },
            ],
            temperature=0.2,
        )
        review = (response.choices[0].message.content or "").strip()
        if not review:
            raise HTTPException(status_code=502, detail="The model returned an empty literature review.")

        references = []
        for index, paper in enumerate(papers, start=1):
            authors = ", ".join(paper.authors) or "Authors not listed"
            year = paper.published[:4] or "n.d."
            paper_id = paper.id.rstrip("/").rsplit("/", 1)[-1]
            reference = f"[{index}] {authors} ({year}). {paper.title}. arXiv:{paper_id}."
            if paper.url:
                reference += f" {paper.url}"
            references.append(reference)

        return {
            "literature_review": f"{review}\n\nReferences\n" + "\n".join(references),
            "paper_count": len(papers),
            "evidence_level": "titles and abstracts",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not generate the topic-based literature review: {str(exc)}",
        ) from exc

