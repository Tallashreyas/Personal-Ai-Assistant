from pathlib import Path
from typing import Literal

from pypdf import PdfReader


SupportedSourceType = Literal["pdf", "note"]


def read_text_file(path: Path) -> str:
    """Read a plain text or markdown file as UTF-8."""
    return path.read_text(encoding="utf-8", errors="ignore")


def read_pdf_file(path: Path) -> str:
    """Extract text from a PDF file using pypdf."""
    reader = PdfReader(str(path))
    pages_text: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        pages_text.append(text)
    return "\n".join(pages_text)


def detect_source_type(path: Path) -> SupportedSourceType:
    """
    For now we keep it simple:
    - files in data/pdfs -> 'pdf'
    - files in data/notes -> 'note'
    """
    if "pdfs" in path.parts:
        return "pdf"
    return "note"


def parse_file(path: Path) -> tuple[str, SupportedSourceType]:
    """
    Parse a file based on its extension and containing folder.

    Returns:
        (text_content, source_type)
    """
    suffix = path.suffix.lower()

    if suffix in {".txt", ".md"}:
        text = read_text_file(path)
    elif suffix == ".pdf":
        text = read_pdf_file(path)
    else:
        raise ValueError(f"Unsupported file type: {suffix} at {path}")

    source_type = detect_source_type(path)
    return text, source_type
