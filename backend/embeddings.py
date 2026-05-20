from sentence_transformers import SentenceTransformer
from typing import List
from config import settings

# ✅ Offline embedding model loaded locally for free
model = SentenceTransformer("all-MiniLM-L6-v2")

def embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    return model.encode(texts).tolist()
