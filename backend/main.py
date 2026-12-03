from contextlib import asynccontextmanager
from typing import List
from pathlib import Path
from uuid import uuid4

import fitz
from agents.reader_agent import reader_agent
from fastapi import FastAPI, Query, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from mcp_client.mcp_client import ArxivMCPClient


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


mcp_client = ArxivMCPClient()

# Module 2: PDF Upload Configuration

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


@asynccontextmanager
async def lifespan(app: FastAPI):
    await mcp_client.connect()
    yield
    await mcp_client.close()


app = FastAPI(
    title="IntelX API",
    description="Backend API for IntelX Research Assistant",
    version="1.0.0",
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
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
    )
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
            max_results=5
        )

        return result

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"MCP search failed: {str(e)}"
        )


# Module 2: PDF Upload and Text Extraction

@app.post("/api/upload")
async def upload_pdf(file: UploadFile = File(...)):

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

        # 4. Extract text using PyMuPDF
    try:
        with fitz.open(
            stream=file_content,
            filetype="pdf"
        ) as pdf_document:

            page_count = len(pdf_document)

            if page_count == 0:
                raise HTTPException(
                    status_code=400,
                    detail="PDF contains no pages"
                )

            extracted_text = "\n".join(
                page.get_text() for page in pdf_document
            )

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Unable to read PDF. The file may be corrupted or password-protected."
        )
        # 5. Process extracted text using Reader Agent
    try:
        reader_result = reader_agent(
            extracted_text,
            file.filename
        )
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    # 5. Generate a unique filename
    document_id = str(uuid4())

    saved_filename = f"{document_id}.pdf"

    file_path = UPLOAD_DIR / saved_filename

    # 6. Save PDF inside uploads folder
    file_path.write_bytes(file_content)

    # 7. Return extracted information
    return {
        "message": "PDF uploaded and processed successfully",
        "document_id": document_id,
        "filename": file.filename,
        "page_count": page_count,
        "extracted_text": extracted_text,
        "reader_result": reader_result
    }