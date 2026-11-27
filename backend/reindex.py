"""Re-index all documents in one step: parse data/ -> data/index_raw.json -> full Chroma rebuild.

Run from backend/:  python reindex.py
"""
import build_vector_store
from ingestion.run_ingestion import run_ingestion

if __name__ == "__main__":
    run_ingestion()
    build_vector_store.main()
