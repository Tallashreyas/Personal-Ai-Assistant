"""Full rebuild of the Chroma collection from data/index_raw.json.

Deletes the collection and recreates it, so chunks from removed or shrunken files never
linger. All chunks are embedded before the old collection is touched, so a failure while
embedding (no internet for the model download, Ctrl+C, ...) leaves the old index in place.

Run `python -m ingestion.run_ingestion` first, or use reindex.py. While the backend is
running, use Re-index in the app instead: two processes must not write to one Chroma store.
"""
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from config import settings
from embeddings import embed_texts
from ingestion.run_ingestion import chunk_metadata
import store

BATCH_SIZE = 500


def refuse_if_backend_running() -> None:
    """Stop a command-line rebuild while the backend is running (pass --force to skip this check)."""
    if "--force" in sys.argv:
        return
    url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/") + "/health"
    try:
        import httpx

        running = httpx.get(url, timeout=1.0).status_code == 200
    except Exception:
        running = False
    if running:
        sys.exit(
            "The backend is running. Click Re-index in the app instead, or stop the backend and run this again.\n"
            "(Two programs writing to the same index at once can leave it empty.)"
        )


def get_project_root() -> Path:
    # backend/build_vector_store.py -> go up 1 level to project root
    return Path(__file__).resolve().parents[1]


def load_index() -> List[Dict[str, Any]]:
    """Load chunk records from data/index_raw.json created by run_ingestion.py"""
    index_path = get_project_root() / "data" / "index_raw.json"
    return json.loads(index_path.read_text(encoding="utf-8"))


def add_records(collection, records: List[Dict[str, Any]], embeddings: List[List[float]]) -> None:
    """Add chunks (with their embeddings) to `collection` in batches Chroma accepts."""
    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start:start + BATCH_SIZE]
        collection.add(
            ids=[r["doc_id"] for r in batch],
            documents=[r["text"] for r in batch],
            embeddings=embeddings[start:start + BATCH_SIZE],
            metadatas=[chunk_metadata(r) for r in batch],
        )
    store.mark_changed()


def replace_collection(records: List[Dict[str, Any]], embeddings: List[List[float]]) -> int:
    """Swap in a new collection holding exactly `records`; returns the number of chunks stored."""
    with store.index_lock:
        client = store.get_client()
        if store.COLLECTION_NAME in {c.name for c in client.list_collections()}:
            client.delete_collection(store.COLLECTION_NAME)
        collection = client.create_collection(
            store.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine", "embedding_model": settings.embedding_model},
        )
        add_records(collection, records, embeddings)
        return collection.count()


def build(records: List[Dict[str, Any]]) -> int:
    """Replace the collection with `records`; returns the number of chunks stored."""
    embeddings = embed_texts([r["text"] for r in records])  # slow part, before anything is deleted
    return replace_collection(records, embeddings)


def main() -> None:
    refuse_if_backend_running()
    records = load_index()
    print(f"Loaded {len(records)} records from index_raw.json; embedding them with {settings.embedding_model} ...")
    count = build(records)
    print(f"Rebuilt '{store.COLLECTION_NAME}' with {count} chunks at {settings.chroma_store}")


if __name__ == "__main__":
    main()
