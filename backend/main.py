from contextlib import asynccontextmanager
from typing import List
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4
import certifi
import ssl

import pymupdf
from agents.reader_agent import reader_agent
from agents.compare_agent import DEFAULT_COMPARISON_QUERY
from fastapi import BackgroundTasks, FastAPI, Query, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from retriever import (
    LLMConfigurationError,
    LLMServiceError,
    close_llm_client,
)
from mcp_client.mcp_client import ArxivMCPClient
from citations import generate_all_citations
from vector_store import index_document_pages
from graph.workflow import research_graph
from agents.supervisor import close_supervisor_client

SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


class Paper(BaseModel):
    id: str
    title: str
    authors: List[str]
    abstract: str
    published: str
    url: str
    pdf_url: str | None = None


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
        default=DEFAULT_COMPARISON_QUERY,
        max_length=2000,
    )


class LiteraturePaper(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=1000)
    authors: List[str] = Field(default_factory=list, max_length=50)
    abstract: str = Field(min_length=1, max_length=12000)
    published: str = Field(default="", max_length=100)
    url: str = Field(default="", max_length=1000)
    pdf_url: str | None = Field(default=None, max_length=1000)


class TopicLiteratureReviewRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    papers: List[LiteraturePaper] = Field(min_length=2, max_length=5)


mcp_client = ArxivMCPClient()

# Module 2: PDF Upload Configuration

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DOCUMENT_STATUS: dict[str, dict] = {}
DOCUMENT_TEXT: dict[str, str] = {}
ARXIV_DOCUMENT_CACHE: dict[str, str] = {}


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


def download_and_index_arxiv_paper(paper: dict) -> str:
    """Download one verified arXiv PDF, extract every page, and index it in ChromaDB."""
    paper_id = paper["id"]
    cached_id = ARXIV_DOCUMENT_CACHE.get(paper_id)
    if cached_id and DOCUMENT_STATUS.get(cached_id, {}).get("status") == "ready":
        return cached_id

    pdf_url = paper.get("pdf_url")
    parsed_url = urlparse(pdf_url or "")
    if parsed_url.scheme != "https" or parsed_url.hostname not in {"arxiv.org", "export.arxiv.org"}:
        raise ValueError(f"arXiv did not provide a valid PDF URL for '{paper.get('title', paper_id)}'.")

    normalized_id = paper_id.split("/abs/", 1)[-1].replace("/", "-")
    filename = f"arxiv-{normalized_id}.pdf"
    document_id = str(uuid4())
    file_path = UPLOAD_DIR / f"{document_id}.pdf"
    request = Request(
        pdf_url,
        headers={"User-Agent": "IntelX-Research-Assistant/1.0"},
    )

    try:
        with urlopen(request, timeout=90, context=SSL_CONTEXT) as response, file_path.open("wb") as saved_file:
            final_host = urlparse(response.geturl()).hostname
            if final_host not in {"arxiv.org", "export.arxiv.org"}:
                raise ValueError("The arXiv PDF request redirected to an unexpected host.")

            first_chunk = response.read(1024 * 1024)
            if not first_chunk.startswith(b"%PDF-"):
                raise ValueError(f"The downloaded file for '{filename}' is not a valid PDF.")
            saved_file.write(first_chunk)
            while chunk := response.read(1024 * 1024):
                saved_file.write(chunk)
    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    process_uploaded_pdf(document_id, file_path, filename)
    status = DOCUMENT_STATUS.get(document_id, {})
    if status.get("status") != "ready":
        raise ValueError(status.get("detail") or f"Could not extract and index '{filename}'.")

    ARXIV_DOCUMENT_CACHE[paper_id] = document_id
    return document_id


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
    """Fetch selected arXiv full texts, compare them, and create a RAG review draft."""
    try:
        topic = request.topic.strip()
        selected_ids = list(dict.fromkeys(paper.id for paper in request.papers))
        if len(topic) < 2:
            raise HTTPException(status_code=422, detail="Enter a research topic with at least two characters.")
        if len(selected_ids) < 2:
            raise HTTPException(status_code=422, detail="Select at least two different papers.")

        search_results = await mcp_client.search_papers(
            query=topic,
            offset=0,
            page_size=5,
        )
        available_papers = {
            paper.get("id"): paper
            for paper in search_results.get("papers", [])
        }
        missing_ids = [paper_id for paper_id in selected_ids if paper_id not in available_papers]
        if missing_ids:
            raise HTTPException(
                status_code=422,
                detail="Some selected papers are no longer in the top five search results. Search again and select papers from the current results.",
            )

        selected_papers = [available_papers[paper_id] for paper_id in selected_ids]
        document_ids = []
        for paper in selected_papers:
            try:
                document_id = await run_in_threadpool(download_and_index_arxiv_paper, paper)
            except Exception as exc:
                title = paper.get("title", paper.get("id", "selected paper"))
                raise HTTPException(
                    status_code=502,
                    detail=f"Could not download or process '{title}': {str(exc)}",
                ) from exc
            document_ids.append(document_id)

        comparison_state = await research_graph.ainvoke(
            {
                "query": (
                    f"For a literature review about {topic}, compare the selected papers' "
                    "research questions, methods, findings, limitations, and gaps."
                ),
                "document_ids": document_ids,
                "context": {},
                "task": "compare",
            },
            config={"configurable": {"mcp_client": mcp_client}},
        )
        comparison_output = comparison_state.get("output", {})
        if comparison_output.get("status") != "ok":
            raise HTTPException(
                status_code=502,
                detail=comparison_output.get("error") or "The selected papers could not be compared.",
            )

        review_state = await research_graph.ainvoke(
            {
                "query": (
                    f"Write a structured literature review about {topic} using the full text "
                    "of the selected papers. Synthesize themes and findings across papers, discuss "
                    "methodological differences and limitations, identify research gaps, and conclude."
                ),
                "document_ids": document_ids,
                "context": {"comparison_summary": comparison_output.get("content", "")},
                "task": "notes",
            },
            config={"configurable": {"mcp_client": mcp_client}},
        )
        review_output = review_state.get("output", {})
        if review_output.get("status") != "ok" or not review_output.get("content", "").strip():
            raise HTTPException(
                status_code=502,
                detail=review_output.get("error") or "The literature review could not be generated.",
            )
        return {
            "literature_review": review_output["content"],
            "comparison": comparison_output.get("content", ""),
            "paper_count": len(document_ids),
            "evidence_level": "full text",
            "data": review_output.get("data", {}),
            "citations": generate_all_citations(selected_papers),
      }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not generate the topic-based literature review: {str(exc)}",
        ) from exc

