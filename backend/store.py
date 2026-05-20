from typing import List, Dict, Any
import chromadb
from chromadb.config import Settings

from config import settings

client = chromadb.PersistentClient(
    path=str(settings.chroma_store),
    settings=Settings(anonymized_telemetry=False)
)

collection = client.get_or_create_collection(
    name="personal_knowledge",
    metadata={"hnsw:space": "cosine"}
)

def add_documents(
    ids: List[str],
    texts: List[str],
    embeddings: List[List[float]],
    metadatas: List[Dict[str, Any]],
) -> None:
    if not texts:
        return
    collection.add(
        ids=ids,
        documents=texts,
        embeddings=embeddings,
        metadatas=metadatas
    )

def query_documents(query: str, top_k: int = 5) -> Dict[str, Any]:
    from embeddings import model
    q_vec = model.encode([query])[0].tolist()
    return collection.query(query_embeddings=[q_vec], n_results=top_k)
