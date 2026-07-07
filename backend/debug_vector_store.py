#!/usr/bin/env python3
"""Debug script to check what's in ChromaDB and test retrieval"""

import sys
from pathlib import Path
from store import collection, query_documents
from embeddings import model
import json

def inspect_collection():
    """Check what's in the collection"""
    print("=" * 70)
    print("COLLECTION INSPECTION")
    print("=" * 70)
    
    # Get collection info
    count = collection.count()
    print(f"Total documents in collection: {count}")
    
    if count == 0:
        print("\n❌ PROBLEM: Collection is empty!")
        print("You need to run: python build_vector_store.py")
        return False
    
    print("\n✅ Collection has documents")
    
    # Get all documents
    all_data = collection.get()
    print(f"\nDocuments in collection: {len(all_data['ids'])}")
    print("\nDocument IDs:")
    for doc_id in all_data['ids'][:5]:
        print(f"  - {doc_id}")
    if len(all_data['ids']) > 5:
        print(f"  ... and {len(all_data['ids']) - 5} more")
    
    return True

def test_queries():
    """Test various queries to see what's being retrieved"""
    print("\n" + "=" * 70)
    print("QUERY TESTING")
    print("=" * 70)
    
    test_queries = [
        "hi",
        "system design",
        "what are my notes about system design",
        "multivariable calculus",
        "lecture 7",
        "chain rule",
    ]
    
    for query_text in test_queries:
        print(f"\n--- Query: '{query_text}' ---")
        results = query_documents(query_text, top_k=5)
        
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        
        if not docs:
            print("  ❌ No results returned")
            continue
        
        print(f"  ✅ Found {len(docs)} results")
        for i, (doc, meta, dist) in enumerate(zip(docs, metas, distances)):
            source = meta.get("source_path", "unknown")
            source_type = meta.get("source_type", "unknown")
            chunk_idx = meta.get("chunk_index", 0)
            # Lower distance = better match
            print(f"\n  [{i+1}] Distance: {dist:.4f} (lower is better)")
            print(f"      Source: {source}")
            print(f"      Type: {source_type} | Chunk: {chunk_idx}")
            print(f"      Text preview: {doc[:100]}...")

def check_embedding_model():
    """Verify embedding model is working"""
    print("\n" + "=" * 70)
    print("EMBEDDING MODEL CHECK")
    print("=" * 70)
    
    test_text = "system design architecture"
    embedding = model.encode([test_text])[0]
    
    print(f"✅ Model working (all-MiniLM-L6-v2)")
    print(f"   Embedding dimension: {len(embedding)}")
    print(f"   Sample values: {embedding[:5]}")

if __name__ == "__main__":
    print("\n🔍 DEBUGGING VECTOR STORE\n")
    
    check_embedding_model()
    
    has_data = inspect_collection()
    
    if has_data:
        test_queries()
    
    print("\n" + "=" * 70)
    print("\nDEBUG COMPLETE")
    print("\nPossible fixes:")
    print("1. If collection is empty: run 'python build_vector_store.py'")
    print("2. If retrieval is returning wrong results:")
    print("   - Consider using a better embedding model (e.g., 'all-mpnet-base-v2')")
    print("   - Or ingest better/more relevant documents")
    print("=" * 70)
