"""Text extraction for the supported document types, page by page where the format has pages.

PowerPoint (.pptx) and Word (.docx) files are ZIP archives of XML, so they are read with the
standard library; only PDFs need a package (pypdf).
"""
import posixpath
import re
import zipfile
from pathlib import Path
from typing import List, Literal, Optional, Tuple
from xml.etree import ElementTree as ET

from pypdf import PdfReader

SupportedSourceType = Literal["pdf", "note"]
Segment = Tuple[Optional[int], str]  # (page or slide number, text); None when the format has no pages

SUPPORTED_EXTENSIONS = {".pdf", ".pptx", ".docx", ".txt", ".md"}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def read_text_file(path: Path) -> str:
    """Plain text or Markdown: UTF-8 (with or without BOM), UTF-16 with BOM, else Windows-1252."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def read_pdf_pages(path: Path) -> List[Segment]:
    """One segment per page. Scanned PDFs (images only) give empty pages."""
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        reader.decrypt("")  # many "protected" PDFs only restrict printing and open with an empty password
    return [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, start=1)]


def _xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    return ET.fromstring(archive.read(name))


def _slide_files(archive: zipfile.ZipFile) -> List[str]:
    """Slide XML files in presentation order (which can differ from their file names)."""
    names = set(archive.namelist())
    try:
        presentation = _xml(archive, "ppt/presentation.xml")
        rels = _xml(archive, "ppt/_rels/presentation.xml.rels")
        targets = {r.get("Id"): r.get("Target", "") for r in rels.iter(f"{_REL}Relationship")}
        ordered = []
        for slide in presentation.iter(f"{_P}sldId"):
            target = targets.get(slide.get(f"{_R}id"), "")
            name = target.lstrip("/") if target.startswith("/") else posixpath.normpath(f"ppt/{target}")
            if name in names:
                ordered.append(name)
        if ordered:
            return ordered
    except (KeyError, ET.ParseError):
        pass
    slides = [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    return sorted(slides, key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))


def _drawing_paragraphs(root: ET.Element) -> List[str]:
    paragraphs = ("".join(t.text or "" for t in p.iter(f"{_A}t")) for p in root.iter(f"{_A}p"))
    return [p for p in paragraphs if p.strip()]


def _drawing_text(root: ET.Element) -> str:
    return "\n".join(_drawing_paragraphs(root))


def _speaker_notes(archive: zipfile.ZipFile, slide: str) -> str:
    rels_name = posixpath.join(posixpath.dirname(slide), "_rels", posixpath.basename(slide) + ".rels")
    try:
        rels = _xml(archive, rels_name)
    except KeyError:
        return ""
    for rel in rels.iter(f"{_REL}Relationship"):
        if rel.get("Type", "").endswith("/notesSlide"):
            name = posixpath.normpath(posixpath.join(posixpath.dirname(slide), rel.get("Target", "")))
            try:
                paragraphs = _drawing_paragraphs(_xml(archive, name))
            except (KeyError, ET.ParseError):
                return ""
            # The notes page also holds the slide number as text; keep only the real notes.
            return "\n".join(p for p in paragraphs if not re.fullmatch(r"\s*\d+\s*", p))
    return ""


def read_pptx_slides(path: Path) -> List[Segment]:
    """One segment per slide: its text, then its speaker notes."""
    segments = []
    with zipfile.ZipFile(path) as archive:
        for number, slide in enumerate(_slide_files(archive), start=1):
            text = _drawing_text(_xml(archive, slide))
            notes = _speaker_notes(archive, slide)
            segments.append((number, f"{text}\n\nSpeaker notes: {notes}" if notes else text))
    return segments


def _docx_paragraph(paragraph: ET.Element) -> str:
    parts = []
    for node in paragraph.iter():
        if node.tag == f"{_W}t":
            parts.append(node.text or "")
        elif node.tag == f"{_W}tab":
            parts.append("\t")
        elif node.tag in (f"{_W}br", f"{_W}cr"):
            parts.append("\n")
    return "".join(parts)


def read_docx(path: Path) -> List[Segment]:
    """The document's paragraphs and tables (one row per line, cells separated by " | ")."""
    with zipfile.ZipFile(path) as archive:
        body = _xml(archive, "word/document.xml").find(f"{_W}body")
    lines = []
    for block in body if body is not None else []:
        if block.tag == f"{_W}p":
            lines.append(_docx_paragraph(block))
        elif block.tag == f"{_W}tbl":
            for row in block.iter(f"{_W}tr"):
                cells = [" ".join(_docx_paragraph(p) for p in cell.iter(f"{_W}p")).strip() for cell in row.iter(f"{_W}tc")]
                lines.append(" | ".join(cells))
    return [(None, "\n".join(line for line in lines if line.strip()))]


def detect_source_type(path: Path) -> SupportedSourceType:
    """Files in data/pdfs are 'pdf' (lecture PDFs and slides); everything else is a 'note'."""
    return "pdf" if "pdfs" in path.parts else "note"


def parse_file(path: Path) -> Tuple[List[Segment], SupportedSourceType]:
    """Text of a supported file as (page or slide number, text) segments, plus its source type."""
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        segments = [(None, read_text_file(path))]
    elif suffix == ".pdf":
        segments = read_pdf_pages(path)
    elif suffix == ".pptx":
        segments = read_pptx_slides(path)
    elif suffix == ".docx":
        segments = read_docx(path)
    else:
        raise ValueError(f"Unsupported file type: {suffix} at {path}")
    return segments, detect_source_type(path)
