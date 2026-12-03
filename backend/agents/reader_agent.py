
import re
from pathlib import Path


def clean_text(text: str) -> str:
    """
    Clean the text extracted from a PDF.
    """

    if not isinstance(text, str) or not text.strip():
        raise ValueError("No readable text found in the PDF.")

    # Normalize line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove unnecessary spaces and tabs
    text = re.sub(r"[ \t]+", " ", text)

    # Remove excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def process_document(extracted_text: str, filename: str) -> dict:
    """
    Process text already extracted from a PDF.

    PyMuPDF extraction is handled by Person 2.
    This function handles the next processing step.
    """

    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF documents are supported.")

    cleaned_text = clean_text(extracted_text)

    words = cleaned_text.split()

    paragraphs = [
        paragraph.strip()
        for paragraph in cleaned_text.split("\n\n")
        if paragraph.strip()
    ]

    return {
        "filename": Path(filename).name,
        "content": cleaned_text,
        "word_count": len(words),
        "character_count": len(cleaned_text),
        "paragraph_count": len(paragraphs),
        "status": "processed"
    }


def reader_agent(extracted_text: str, filename: str) -> dict:
    """
    Main function to be called by the backend.
    """

    return process_document(extracted_text, filename)
