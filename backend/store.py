import logging
import threading
from functools import lru_cache
from typing import Any, Dict

from config import settings
from embeddings import embed_texts

logger = logging.getLogger(__name__)

COLLECTION_NAME = "personal_knowledge"

# Held while the collection is searched or replaced, so a search never sees a half-built index.
index_lock = threading.RLock()

# Goes up whenever chunks are added or deleted, so copies of the index (the keyword corpus in
# rag.py) are refreshed even when a changed file happens to keep the same number of chunks.
_revision = 0


def mark_changed() -> None:
    global _revision
    with index_lock:
        _revision += 1


def revision() -> int:
    return _revision


@lru_cache(maxsize=1)
def get_client():
    import chromadb  # deferred so tests can import this module without opening the store
    from chromadb.config import Settings as ChromaSettings

    return chromadb.PersistentClient(
        path=str(settings.chroma_store),
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def get_collection():
    """The document collection, or None if nothing has been indexed yet.

    Only a rebuild creates the collection. Looking it up never does: if a search created an
    empty one while `python reindex.py` was rebuilding in another process, the rebuild would
    fail and leave the index empty.
    """
    client = get_client()
    if COLLECTION_NAME not in {c.name for c in client.list_collections()}:
        return None
    collection = client.get_collection(COLLECTION_NAME)
    built_with = (collection.metadata or {}).get("embedding_model")
    if built_with != settings.embedding_model and collection.count() > 0:
        logger.error(
            "Collection '%s' was built with embedding model %r but EMBEDDING_MODEL is %r. "
            "Re-index with the new model: restart the backend, or click 'Check the data folder for changes' in the app.",
            COLLECTION_NAME, built_with or "unknown", settings.embedding_model,
        )
    return collection


def chunk_count() -> int:
    collection = get_collection()
    return collection.count() if collection is not None else 0


def query_documents(query: str, top_k: int = 5) -> Dict[str, Any]:
    """Semantic search. n_results is clamped to the collection size."""
    collection = get_collection()
    n_results = min(top_k, collection.count()) if collection is not None else 0
    if n_results <= 0:
        return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
    return collection.query(query_embeddings=embed_texts([query]), n_results=n_results)
