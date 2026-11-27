import logging
from functools import lru_cache
from typing import Any, Dict

from config import settings
from embeddings import embed_texts

logger = logging.getLogger(__name__)

COLLECTION_NAME = "personal_knowledge"


@lru_cache(maxsize=1)
def get_client():
    import chromadb  # deferred so tests can import this module without opening the store
    from chromadb.config import Settings as ChromaSettings

    return chromadb.PersistentClient(
        path=str(settings.chroma_store),
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def get_collection():
    # Looked up per call (cheap) so a rebuild by build_vector_store.py is picked up without a restart.
    return get_client().get_or_create_collection(
        name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
    )


def query_documents(query: str, top_k: int = 5) -> Dict[str, Any]:
    """Semantic search. n_results is clamped to the collection size."""
    collection = get_collection()
    n_results = min(top_k, collection.count())
    if n_results <= 0:
        return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
    return collection.query(query_embeddings=embed_texts([query]), n_results=n_results)
