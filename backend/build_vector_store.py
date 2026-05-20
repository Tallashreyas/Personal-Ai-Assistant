import json
from pathlib import Path
from typing import Any, Dict, List

from config import settings
from embeddings import embed_texts
from store import add_documents
from store import query_documents



def get_project_root() -> Path:
    # backend/build_vector_store.py -> go up 1 level to project root
    return Path(__file__).resolve().parents[1]


def load_index() -> List[Dict[str, Any]]:
    """
    Load chunk records from data/index_raw.json created by run_ingestion.py
    """
    project_root = get_project_root()
    index_path = project_root / "data" / "index_raw.json"
    data = json.loads(index_path.read_text(encoding="utf-8"))
    return data


def main() -> None:
    records = load_index()
    print(f"Loaded {len(records)} records from index_raw.json")

    if not records:
        print("No records to store. Run ingestion first.")
        return

    texts = [r["text"] for r in records]
    ids = [r["doc_id"] for r in records]
    metadatas = [
        {
            "source_path": r["source_path"],
            "source_type": r["source_type"],
            "chunk_index": r["chunk_index"],
            "ingested_at": r.get("ingested_at"),
        }
        for r in records
    ]

    print("Creating embeddings...")
    embeddings = embed_texts(texts)
    print(f"Got {len(embeddings)} embeddings.")

    add_documents(ids=ids, texts=texts, embeddings=embeddings, metadatas=metadatas)

    print(f"Stored {len(texts)} chunks in ChromaDB at {settings.chroma_store}")



if __name__ == "__main__":
    main()
