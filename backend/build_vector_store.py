"""Full rebuild of the Chroma collection from data/index_raw.json.

Deletes the collection and recreates it, so chunks from removed or shrunken
files never linger. Run `python -m ingestion.run_ingestion` first, or use reindex.py.
"""
import json
from pathlib import Path
from typing import Any, Dict, List

from config import settings
from embeddings import embed_texts
import store

BATCH_SIZE = 500


def get_project_root() -> Path:
    # backend/build_vector_store.py -> go up 1 level to project root
    return Path(__file__).resolve().parents[1]


def load_index() -> List[Dict[str, Any]]:
    """Load chunk records from data/index_raw.json created by run_ingestion.py"""
    index_path = get_project_root() / "data" / "index_raw.json"
    return json.loads(index_path.read_text(encoding="utf-8"))


def main() -> None:
    records = load_index()
    print(f"Loaded {len(records)} records from index_raw.json")

    client = store.get_client()
    if store.COLLECTION_NAME in {c.name for c in client.list_collections()}:
        client.delete_collection(store.COLLECTION_NAME)
    collection = client.create_collection(
        store.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_model": settings.embedding_model},
    )

    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start:start + BATCH_SIZE]
        texts = [r["text"] for r in batch]
        collection.add(
            ids=[r["doc_id"] for r in batch],
            documents=texts,
            embeddings=embed_texts(texts),
            metadatas=[
                {
                    "source_path": r["source_path"],
                    "source_type": r["source_type"],
                    "chunk_index": r["chunk_index"],
                    "ingested_at": r["ingested_at"],
                }
                for r in batch
            ],
        )
        print(f"  embedded {start + len(batch)}/{len(records)}")

    print(
        f"Rebuilt '{store.COLLECTION_NAME}' with {collection.count()} chunks "
        f"({settings.embedding_model}) at {settings.chroma_store}"
    )


if __name__ == "__main__":
    main()
