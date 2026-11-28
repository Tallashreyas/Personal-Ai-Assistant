"""Re-index all documents in one step: parse data/ -> data/index_raw.json -> full Chroma rebuild.

Run from backend/ with the backend STOPPED:  python reindex.py
While the backend is running, click Re-index in the app instead: two programs must not write
to one Chroma store at the same time (that can leave the index empty).
"""
import build_vector_store
from ingestion.run_ingestion import run_ingestion

if __name__ == "__main__":
    build_vector_store.refuse_if_backend_running()
    records = run_ingestion()
    print(f"Embedding {len(records)} chunks ...")
    print(f"Done: {build_vector_store.build(records)} chunks indexed.")
