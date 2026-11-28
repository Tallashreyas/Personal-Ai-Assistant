"""Inspect the Chroma collection and show what retrieval returns for some queries.

Run from backend/:  python -m scripts.debug_vector_store ["your query" ...]
"""
import sys
from pathlib import PureWindowsPath

import rag
import store
from config import settings
from embeddings import get_model

DEFAULT_QUERIES = [
    "hi",
    "what are my notes about system design",
    "chain rule for functions of two variables",
    "multivariable calculus",
    "how do I deploy kubernetes",
]


def main(queries):
    sys.stdout.reconfigure(errors="replace")  # PDF text may not fit the Windows console code page
    model = get_model()
    print(f"Embedding model: {settings.embedding_model} "
          f"(dim {model.get_sentence_embedding_dimension()}, max_seq_length {model.max_seq_length})")

    collection = store.get_collection()
    count = collection.count() if collection is not None else 0
    print(f"Collection '{store.COLLECTION_NAME}': {count} chunks, "
          f"metadata {collection.metadata if collection is not None else None}")
    if count == 0:
        print("Nothing is indexed. Click Re-index in the app, or stop the backend and run: python reindex.py")
        return

    data = collection.get(include=["documents", "metadatas"])
    longest = max(len(model.tokenizer(doc)["input_ids"]) for doc in data["documents"])
    print(f"Longest chunk: {longest} embedding tokens (model truncates above {model.max_seq_length})")
    paths = sorted({m.get("source_path", "?") for m in data["metadatas"]})
    print(f"Sources: {paths}")

    print(f"\nRAG_MAX_DISTANCE = {settings.rag_max_distance} (lower distance = closer)")
    for query in queries:
        print(f"\n--- {query!r}  terms={rag.tokenize(query)}")
        rows = rag._search_rows(query, 5)
        for row in rows:
            dist = "  -   " if row["distance"] is None else f"{row['distance']:.4f}"
            name = PureWindowsPath(row["metadata"].get("source_path", "?")).name
            preview = row["document"][:70].replace("\n", " ")
            print(f"  dist {dist}  kw_hits {row['keyword_hits']}  {name}#{row['metadata'].get('chunk_index')}  {preview}")


if __name__ == "__main__":
    main(sys.argv[1:] or DEFAULT_QUERIES)
