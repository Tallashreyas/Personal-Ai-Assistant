#!/usr/bin/env python3
"""Simple test to check if embeddings are working correctly"""

import sys
from pathlib import Path
import json

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from embeddings import embed_texts
import numpy as np

# Load the index to see what documents we have
index_path = Path(__file__).parent.parent / "data" / "index_raw.json"
records = json.loads(index_path.read_text())

print("=" * 70)
print("EMBEDDING SIMILARITY TEST")
print("=" * 70)

# Test queries
queries = [
    "hi",
    "system design",
    "what are my notes about system design",
]

# Create embeddings for documents and queries
doc_texts = [r["text"] for r in records]
doc_sources = [r["source_path"].split("\\")[-1] for r in records]
doc_embeddings = embed_texts(doc_texts)
query_embeddings = embed_texts(queries)

# For each query, find most similar documents
for query_idx, query_text in enumerate(queries):
    print(f"\nQuery: '{query_text}'")
    query_vec = np.array(query_embeddings[query_idx])
    
    # Compute similarity with all documents
    similarities = []
    for doc_idx, doc_vec in enumerate(doc_embeddings):
        # Cosine similarity
        similarity = np.dot(query_vec, doc_vec) / (np.linalg.norm(query_vec) * np.linalg.norm(doc_vec))
        similarities.append((similarity, doc_idx, doc_sources[doc_idx]))
    
    # Sort by similarity (descending)
    similarities.sort(reverse=True)
    
    print("  Top matches:")
    for rank, (sim, doc_idx, source) in enumerate(similarities[:3], 1):
        text_preview = doc_texts[doc_idx][:80].replace("\n", " ")
        print(f"    [{rank}] Similarity: {sim:.4f}")
        print(f"        Source: {source}")
        print(f"        Text: {text_preview}...")

print("\n" + "=" * 70)
print("\nThis shows what the embedding model thinks are the best matches.")
print("If this is working correctly but the assistant returns wrong results,")
print("the issue is in the RAG or LLM response generation, not embeddings.")
print("=" * 70)
