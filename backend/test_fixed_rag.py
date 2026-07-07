#!/usr/bin/env python3
"""Test the fixed RAG system with reranking"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from rag import answer_rag_question

print("=" * 70)
print("TESTING FIXED RAG SYSTEM")
print("=" * 70)

test_cases = [
    ("system design", 8),
    ("what are my notes about system design", 8),
    ("hi", 5),
]

for query, top_k in test_cases:
    print(f"\n🔍 Query: '{query}' (top_k={top_k})")
    result = answer_rag_question(query, top_k=top_k)
    
    print(f"\n📝 Answer:\n{result['answer'][:300]}...")
    
    print(f"\n📚 Sources used:")
    if result['sources']:
        for i, source_meta in enumerate(result['sources'][:3], 1):
            source_path = source_meta.get('source_path', 'unknown')
            source_name = Path(source_path).name if source_path else 'unknown'
            print(f"   [{i}] {source_name}")
    else:
        print("   None")

print("\n" + "=" * 70)
print("✅ TEST COMPLETE")
print("If 'system design' queries return test_note.txt, the fix worked!")
print("=" * 70)
