
import re
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import urlparse


def get_year(published: str) -> str:
    """Extract the publication year from an ISO date."""
    if not published:
        return "n.d."

    try:
        return str(datetime.fromisoformat(published.replace("Z", "+00:00")).year)
    except (ValueError, TypeError):
        match = re.search(r"\b(19|20)\d{2}\b", published)
        return match.group(0) if match else "n.d."


def get_arxiv_id(paper: dict) -> str:
    """Extract the ArXiv identifier from the paper metadata."""
    paper_id = str(paper.get("id", "")).strip()
    parsed = urlparse(paper_id)

    if parsed.scheme and parsed.netloc:
        paper_id = PurePosixPath(parsed.path).name

    paper_id = re.sub(r"^arXiv:", "", paper_id, flags=re.IGNORECASE)
    return paper_id


def get_authors(paper: dict) -> list:
    authors = paper.get("authors") or []

    if isinstance(authors, str):
        authors = [authors]

    return [str(author).strip() for author in authors if str(author).strip()]


def ieee_author_name(name: str) -> str:
    parts = name.split()
    if len(parts) < 2:
        return name

    initials = " ".join(f"{part[0]}." for part in parts[:-1])
    return f"{initials} {parts[-1]}"


def apa_author_name(name: str) -> str:
    parts = name.split()
    if len(parts) < 2:
        return name

    initials = " ".join(f"{part[0]}." for part in parts[:-1])
    return f"{parts[-1]}, {initials}"


def bibtex_escape(value: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
    }

    return "".join(replacements.get(char, char) for char in value)


def generate_all_citations(papers: list) -> list:
    """Generate IEEE, APA, MLA, and BibTeX citations for ArXiv papers."""
    citations = []

    for paper in papers:
        title = str(paper.get("title") or "Untitled paper").strip()
        authors = get_authors(paper)
        year = get_year(paper.get("published", ""))
        arxiv_id = get_arxiv_id(paper)
        url = str(paper.get("url") or paper.get("id") or "").strip()

        author_text = ", ".join(authors) if authors else "Unknown author"

        # IEEE
        ieee_authors = (
            ", ".join(ieee_author_name(author) for author in authors)
            if authors else "Unknown author"
        )
        ieee = (
            f'{ieee_authors}, "{title}," arXiv preprint '
            f"arXiv:{arxiv_id}, {year}. {url}"
        )

        # APA
        apa_authors = (
            ", ".join(apa_author_name(author) for author in authors)
            if authors else "Unknown author"
        )
        apa = (
            f"{apa_authors} ({year}). {title}. "
            f"arXiv. {url}"
        )

        # MLA
        mla = (
            f'{author_text}. "{title}." '
            f"arXiv, {year}, arXiv:{arxiv_id}. {url}"
        )

        # BibTeX
        first_author = authors[0].split()[-1] if authors else "unknown"
        citation_key = re.sub(
            r"[^A-Za-z0-9]",
            "",
            f"{first_author}{year}{arxiv_id}"
        )

        bibtex = (
            f"@misc{{{citation_key},\n"
            f"  title = {{{bibtex_escape(title)}}},\n"
            f"  author = {{{bibtex_escape(' and '.join(authors))}}},\n"
            f"  year = {{{year}}},\n"
            f"  eprint = {{{bibtex_escape(arxiv_id)}}},\n"
            f"  archivePrefix = {{arXiv}},\n"
            f"  url = {{{bibtex_escape(url)}}}\n"
            f"}}"
        )

        citations.append({
            "title": title,
            "arxiv_id": arxiv_id,
            "ieee": ieee,
            "apa": apa,
            "mla": mla,
            "bibtex": bibtex,
        })

    return citations
