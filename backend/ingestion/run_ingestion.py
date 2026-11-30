import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .chunker import rag_chunk_text
from .parsers import SUPPORTED_EXTENSIONS, parse_file


def get_project_root() -> Path:
    # backend/ingestion/run_ingestion.py -> go up 2 levels to project root
    return Path(__file__).resolve().parents[2]


def collect_source_files(data_dir: Path) -> List[Path]:
    """Supported files in data/pdfs and data/notes (any depth).

    Hidden files, upload temp files and Office lock files ("~$Lecture.pptx", created while a
    file is open in PowerPoint or Word) are skipped.
    """
    files: List[Path] = []
    for subdir in ("pdfs", "notes"):
        folder = data_dir / subdir
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS and not path.name.startswith((".", "~$")):
                files.append(path)
    return sorted(files)


def build_doc_id(source_path: str, index: int) -> str:
    """Stable chunk ID from the path relative to data/, e.g. "data/notes/a.txt_chunk_0"."""
    return f"data/{source_path}_chunk_{index}"


def file_hash(path: Path) -> str:
    """SHA-1 of the file's bytes: re-indexing skips files whose hash hasn't changed."""
    digest = hashlib.sha1()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def ingest_file(file_path: Path, data_dir: Path) -> List[Dict[str, Any]]:
    """Parse and chunk one file. PDFs and slides are chunked page by page, so every chunk knows its page."""
    segments, source_type = parse_file(file_path)
    # Relative to data/ with forward slashes: portable, and no local user paths leak to the UI.
    source_path = file_path.relative_to(data_dir).as_posix()
    digest = file_hash(file_path)
    ingested_at = datetime.now(timezone.utc).isoformat()
    records: List[Dict[str, Any]] = []
    for page, text in segments:
        chunks = rag_chunk_text(text, source=source_path, max_tokens=300, overlap_tokens=60,
                                extra_metadata={"source_type": source_type})
        for chunk in chunks:
            index = len(records)
            record = {
                "doc_id": build_doc_id(source_path, index),
                "source_path": source_path,
                "source_type": source_type,
                "chunk_index": index,
                "ingested_at": ingested_at,
                "file_hash": digest,
                "text_preview": (chunk.text[:120] + "...") if len(chunk.text) > 120 else chunk.text,
                "text": chunk.text,
                "token_count": chunk.token_count,
                "chunk_id": chunk.id,
            }
            if page is not None:
                record["page"] = page
            records.append(record)
    return records


def chunk_metadata(record: Dict[str, Any]) -> Dict[str, Any]:
    """What is stored in Chroma next to a chunk (Chroma metadata values can't be None)."""
    keys = ("source_path", "source_type", "chunk_index", "ingested_at", "file_hash", "page")
    return {key: record[key] for key in keys if record.get(key) is not None}


def run_ingestion() -> List[Dict[str, Any]]:
    """Parse and chunk every file in data/, write data/index_raw.json and return its records."""
    project_root = get_project_root()
    data_dir = project_root / "data"

    output_path = data_dir / "index_raw.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Project root: {project_root}")
    print(f"Data directory: {data_dir}")

    source_files = collect_source_files(data_dir)
    print(f"Found {len(source_files)} source files.")

    all_chunks: List[Dict[str, Any]] = []
    for file_path in source_files:
        print(f"Parsing: {file_path}")
        try:
            records = ingest_file(file_path, data_dir)
        except Exception as e:
            print(f"  !! Failed to parse {file_path}: {e}")
            continue
        print(f"  -> {len(records)} chunks generated")
        all_chunks.extend(records)

    print(f"Total chunks: {len(all_chunks)}")
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    print("Ingestion complete.")
    return all_chunks


if __name__ == "__main__":
    run_ingestion()
