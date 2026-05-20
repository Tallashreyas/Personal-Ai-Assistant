import json
from pathlib import Path
from typing import Any, Dict, List, Literal
from datetime import datetime, timezone

from .parsers import parse_file
from .chunker import rag_chunk_text


SupportedSourceType = Literal["pdf", "note"]


def get_project_root() -> Path:
    # backend/ingestion/run_ingestion.py -> go up 2 levels to project root
    return Path(__file__).resolve().parents[2]


def collect_source_files(data_dir: Path) -> List[Path]:
    """
    Collect all supported source files from:
    - data/pdfs
    - data/notes
    """
    exts = {".pdf", ".txt", ".md"}
    files: list[Path] = []
    for subdir in ("pdfs", "notes"):
        folder = data_dir / subdir
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in exts:
                files.append(path)
    return files


def build_doc_id(path: Path, index: int) -> str:
    # Create stable chunk ID relative to data folder
    root = get_project_root()
    try:
        relative = path.relative_to(root / "data")
        rel_str = str(relative).replace("\\", "/")
    except ValueError:
        rel_str = path.name
    return f"data/{rel_str}_chunk_{index}"


def run_ingestion() -> None:
    project_root = get_project_root()
    data_dir = project_root / "data"

    output_path = data_dir / "index_raw.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Project root: {project_root}")
    print(f"Data directory: {data_dir}")

    source_files = collect_source_files(data_dir)
    print(f"Found {len(source_files)} source files.")

    all_chunks: list[Dict[str, Any]] = []

    for file_path in source_files:
        print(f"Parsing: {file_path}")
        try:
            text, source_type = parse_file(file_path)
        except Exception as e:
            print(f"  !! Failed to parse {file_path}: {e}")
            continue

        chunks = rag_chunk_text(
            text,
            source=str(file_path),
            max_tokens=300,
            overlap_tokens=60,
            extra_metadata={"source_type": source_type}
        )
        print(f"  -> {len(chunks)} chunks generated")

        for chunk in chunks:
            record = {
                "doc_id": build_doc_id(file_path, chunk.chunk_index),
                "source_path": str(file_path),
                "source_type": source_type,
                "chunk_index": chunk.chunk_index,
                "ingested_at": datetime.now(timezone.utc).isoformat(),
                "text_preview": (chunk.text[:120] + "...") if len(chunk.text) > 120 else chunk.text,
                "text": chunk.text,
                "token_count": chunk.token_count,
                "chunk_id": chunk.id,
            }
            all_chunks.append(record)

    print(f"Total chunks: {len(all_chunks)}")
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    print("Ingestion complete.")


if __name__ == "__main__":
    run_ingestion()
