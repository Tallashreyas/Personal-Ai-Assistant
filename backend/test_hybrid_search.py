#!/usr/bin/env python3
"""Test hybrid search to verify system design query returns the note"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from rag import hybrid_search

print("=" * 70)
print("HYBRID SEARCH TEST")
print("=" * 70)

test_queries = [
    ("system design", 8),
    ("what are my notes about system design", 8),
]

for query, top_k in test_queries:
    print(f"\n🔍 Query: '{query}'")
    results = hybrid_search(query, top_k)
    
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    
    print(f"   Found {len(docs)} results:")
    for i, (doc, meta) in enumerate(zip(docs[:3], metas[:3]), 1):
        source = meta.get('source_path', 'unknown')
        source_name = Path(source).name if source else 'unknown'
        preview = doc[:80].replace("\n", " ")
        print(f"   [{i}] {source_name}")
        print(f"       {preview}...")

print("\n" + "=" * 70)
print("✅ TEST COMPLETE")
print("If test_note.txt appears in top results, hybrid search is working!")
print("=" * 70)
