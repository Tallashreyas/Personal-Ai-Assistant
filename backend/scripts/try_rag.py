"""Run the full RAG pipeline (retrieval + Ollama) for a few questions and print the results.

Run from backend/:  python -m scripts.try_rag ["your question" ...]
"""
import sys

from rag import answer_rag_question

DEFAULT_QUERIES = [
    "What are my notes about system design?",
    "chain rule for functions of two variables",
    "hi",
]

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # PDF text may not fit the Windows console code page
    for query in sys.argv[1:] or DEFAULT_QUERIES:
        result = answer_rag_question(query, top_k=8)
        print("=" * 70)
        print(f"Q: {query}")
        print(f"used_documents: {result['used_documents']}")
        print("sources:", [f"{s.get('source_path')}#{s.get('chunk_index')}" for s in result["sources"]])
        print(f"A: {result['answer']}")
