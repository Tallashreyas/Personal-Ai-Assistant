from rag import _build_context  # internal retrieval
q = "system design"
ctx, sources = _build_context(q, 3)

print("Context length:", len(ctx), "✅")
print("Sources found:", len(sources), "✅")
