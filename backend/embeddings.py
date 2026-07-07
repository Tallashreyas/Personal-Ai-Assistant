from sentence_transformers import SentenceTransformer
from typing import List
from config import settings

# ✅ Better embedding model with improved semantic understanding
# all-mpnet-base-v2 provides much better semantic matching than all-MiniLM-L6-v2
# Trade-off: slightly larger (~438MB) and a bit slower, but significantly better quality
model = SentenceTransformer("all-mpnet-base-v2")

def embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    return model.encode(texts).tolist()
