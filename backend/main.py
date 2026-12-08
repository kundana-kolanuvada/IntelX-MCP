from contextlib import asynccontextmanager
from typing import List
from pathlib import Path
from uuid import uuid4

import pymupdf
from agents.reader_agent import reader_agent
from fastapi import BackgroundTasks, FastAPI, Query, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agents.retriever_agent import (
    LLMConfigurationError,
    LLMServiceError,
    answer_question,
    close_llm_client,
)
from mcp_client.mcp_client import ArxivMCPClient
from vector_store import index_document_pages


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
    document_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=2000)


mcp_client = ArxivMCPClient()

# Module 2: PDF Upload Configuration

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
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
        result = await mcp_client.search_papers(
            query=q,
            offset=offset,
            page_size=page_size,
        )

        return result

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"MCP search failed: {str(e)}"
        )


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

    # 2. Read uploaded file (with size limit)
    file_content = await file.read(MAX_FILE_SIZE + 1)

    if not file_content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty"
        )

    if len(file_content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File size must not exceed 10 MB"
        )

    # 3. Check PDF file signature
    if not file_content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file"
        )

    # Save the original PDF first; extraction and embedding run after we respond.
    document_id = str(uuid4())
    saved_filename = f"{document_id}.pdf"
    file_path = UPLOAD_DIR / saved_filename
    try:
        file_path.write_bytes(file_content)
    except OSError as e:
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
    document = DOCUMENT_STATUS.get(request.document_id)
    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Uploaded paper was not found. Please upload it again.",
        )
    if document["status"] == "processing":
        raise HTTPException(
            status_code=409,
            detail="The paper is still being prepared. Try again shortly.",
        )
    if document["status"] == "failed":
        raise HTTPException(
            status_code=422,
            detail="This paper could not be processed. Please upload it again.",
        )

    try:
        return await run_in_threadpool(
            answer_question,
            request.document_id,
            request.question,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
