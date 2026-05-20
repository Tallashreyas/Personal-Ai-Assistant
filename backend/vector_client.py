from pathlib import Path
import chromadb
from chromadb.config import Settings as CS
from config import settings

chroma_path = Path(settings.chroma_store)

_client = None
_collection = None

def get_vector_collection():
    global _client, _collection
    if _client is None:
        _client = chromadb.PersistentClient(path=str(chroma_path), settings=CS(anonymized_telemetry=False))
    if _collection is None:
        _collection = _client.get_or_create_collection("personal_knowledge", metadata={"hnsw:space": "cosine"})
    return _collection
