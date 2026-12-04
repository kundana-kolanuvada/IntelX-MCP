from pathlib import Path
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction


BACKEND_DIR = Path(__file__).resolve().parent
CHROMA_DIR = BACKEND_DIR / "chroma_db"
COLLECTION_NAME = "intelx_pdf_chunks"
CHUNK_WORDS = 180
CHUNK_OVERLAP_WORDS = 30
ADD_BATCH_SIZE = 128

_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
_collection = _client.get_or_create_collection(
    name=COLLECTION_NAME,
    embedding_function=DefaultEmbeddingFunction(),
    metadata={"hnsw:space": "cosine"},
)


def _make_chunks(page_texts: list[str]) -> list[tuple[str, int, int]]:
    """Split PDF pages into overlapping word chunks, preserving page numbers."""
    chunks: list[tuple[str, int, int]] = []

    for page_number, page_text in enumerate(page_texts, start=1):
        words = page_text.split()
        if not words:
            continue

        start = 0
        chunk_number = 0
        while start < len(words):
            end = min(start + CHUNK_WORDS, len(words))
            chunk = " ".join(words[start:end]).strip()
            if chunk:
                chunks.append((chunk, page_number, chunk_number))
                chunk_number += 1

            if end == len(words):
                break
            start = end - CHUNK_OVERLAP_WORDS

    return chunks


def index_document_pages(
    document_id: str,
    filename: str,
    page_texts: list[str],
) -> int:
    """Embed and persist a document's text chunks; return the chunk count."""
    chunks = _make_chunks(page_texts)
    if not chunks:
        raise ValueError("No readable text was found to index.")

    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []

    safe_filename = Path(filename).name
    for text, page_number, chunk_number in chunks:
        ids.append(f"{document_id}-p{page_number}-c{chunk_number}")
        documents.append(text)
        metadatas.append(
            {
                "document_id": document_id,
                "filename": safe_filename,
                "page": page_number,
                "chunk": chunk_number,
            }
        )

    try:
        for start in range(0, len(ids), ADD_BATCH_SIZE):
            end = start + ADD_BATCH_SIZE
            _collection.add(
                ids=ids[start:end],
                documents=documents[start:end],
                metadatas=metadatas[start:end],
            )
    except Exception:
        # Avoid leaving a partially indexed document if a later batch fails.
        _collection.delete(where={"document_id": document_id})
        raise

    return len(chunks)


def retrieve_relevant_chunks(
    document_id: str,
    question: str,
    n_results: int = 4,
) -> list[dict[str, Any]]:
    """Return the closest chunks for a document, ready for the RAG agent."""
    clean_question = question.strip()
    if not clean_question:
        return []

    document_records = _collection.get(
        where={"document_id": document_id},
        include=["metadatas"],
    )
    available_count = len(document_records.get("ids", []))
    if available_count == 0:
        return []

    result_count = max(1, min(n_results, available_count))
    results = _collection.query(
        query_texts=[clean_question],
        n_results=result_count,
        where={"document_id": document_id},
        include=["documents", "metadatas", "distances"],
    )

    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    return [
        {
            "text": text,
            "document_id": metadata["document_id"],
            "filename": metadata["filename"],
            "page": metadata["page"],
            "chunk": metadata["chunk"],
            "distance": distances[index] if index < len(distances) else None,
        }
        for index, (text, metadata) in enumerate(zip(documents, metadatas))
    ]


def delete_document_chunks(document_id: str) -> None:
    """Remove a document's chunks from ChromaDB."""
    _collection.delete(where={"document_id": document_id})
