"""Debug script to see what context is being retrieved"""
from store import query_documents

query = "system design"
results = query_documents(query, top_k=5)

docs = results.get("documents", [[]])[0]
metas = results.get("metadatas", [[]])[0]

print(f"\nQuery: '{query}'")
print(f"\nRetrieved {len(docs)} documents:\n")
print("=" * 80)

for i, (doc, meta) in enumerate(zip(docs, metas), 1):
    print(f"\nDocument {i}:")
    print(f"Source: {meta.get('source_path', 'Unknown')}")
    print(f"Chunk index: {meta.get('chunk_index', 'Unknown')}")
    print(f"Content preview: {doc[:200]}...")
    print("-" * 80)

