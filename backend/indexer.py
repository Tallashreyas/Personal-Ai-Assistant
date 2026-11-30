"""Keeps the document index in step with data/, inside the running backend.

sync() embeds only files that are new or changed since they were indexed (compared by SHA-1)
and drops files that were removed, so adding one PDF doesn't re-embed the whole library. With
no index yet, or one built with a different embedding model, it rebuilds everything.

Running inside the server process means only one process ever writes to the Chroma store;
running `python reindex.py` next to a running backend is what can corrupt or empty it.
"""
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import build_vector_store
import library
import rag
import store
from config import settings
from embeddings import embed_texts
from ingestion.run_ingestion import collect_source_files, file_hash, ingest_file

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_state: Dict[str, Any] = {
    "running": False, "done": 0, "total": 0, "current": None,
    "error": None, "finished_at": None, "chunks": None,
}
_queued = False  # something changed while a sync was running: sync again when it finishes
_empty: Dict[str, str] = {}  # path -> hash of files that contain no text (e.g. scanned PDFs)
_failed: Dict[str, str] = {}  # path -> why the file couldn't be read


def _progress(**changes: Any) -> None:
    with _lock:
        _state.update(changes)


def _note(path: str, empty_hash: Optional[str] = None, error: Optional[str] = None) -> None:
    """Remember why a file has no passages in the index (or forget it, with no arguments)."""
    with _lock:
        _empty.pop(path, None)
        _failed.pop(path, None)
        if empty_hash:
            _empty[path] = empty_hash
        if error:
            _failed[path] = error


def _indexed_hashes(collection) -> Dict[str, Optional[str]]:
    """source_path -> file hash stored with its chunks (None for chunks indexed before hashes were stored)."""
    return {
        meta.get("source_path"): meta.get("file_hash")
        for meta in collection.get(include=["metadatas"])["metadatas"]
    }


def sync(progress: Callable[..., None] = _progress) -> Dict[str, Any]:
    """Make the index match data/. Returns {"chunks", "updated", "removed"}."""
    root = library.data_dir()
    files = {path.relative_to(root).as_posix(): path for path in collect_source_files(root)}
    hashes = {rel: file_hash(path) for rel, path in files.items()}

    with store.index_lock:
        collection = store.get_collection()
        meta = (collection.metadata or {}) if collection is not None else {}
        rebuild = collection is None or meta.get("embedding_model") != settings.embedding_model
        indexed = {} if rebuild else _indexed_hashes(collection)

    with _lock:
        known_empty = dict(_empty)
    todo = [rel for rel in files if rebuild or (indexed.get(rel) != hashes[rel] and known_empty.get(rel) != hashes[rel])]
    removed = [rel for rel in indexed if rel not in files]
    progress(total=len(todo), done=0)

    all_records: List[Dict[str, Any]] = []
    all_embeddings: List[List[float]] = []
    for done, rel in enumerate(todo):
        progress(current=rel, done=done)
        try:
            records = ingest_file(files[rel], root)
            embeddings = embed_texts([r["text"] for r in records])
        except Exception as e:  # one unreadable file shouldn't stop the rest
            logger.warning("Couldn't index %s: %s", rel, e)
            _note(rel, error=str(e))
            continue
        _note(rel, empty_hash=None if records else hashes[rel])
        if rebuild:
            all_records += records
            all_embeddings += embeddings
        else:
            with store.index_lock:
                collection.delete(where={"source_path": rel})
                store.mark_changed()
                build_vector_store.add_records(collection, records, embeddings)
    progress(current=None, done=len(todo))

    if rebuild:
        chunks = build_vector_store.replace_collection(all_records, all_embeddings)
    else:
        with store.index_lock:
            for rel in removed:
                collection.delete(where={"source_path": rel})
                store.mark_changed()
            chunks = collection.count()
    for rel in set(known_empty) | set(status()["failed"]):
        if rel not in files:
            _note(rel)
    return {"chunks": chunks, "updated": todo, "removed": removed}


def start_sync() -> bool:
    """Run sync() in a background thread. If one is already running, it runs again once that finishes."""
    global _queued
    with _lock:
        if _state["running"]:
            _queued = True
            return False
        _state.update(running=True, error=None, done=0, total=0, current=None)
    threading.Thread(target=_sync_in_background, name="index-sync", daemon=True).start()
    return True


start_reindex = start_sync  # the name used by earlier versions


def _sync_in_background() -> None:
    global _queued
    while True:
        try:
            result = sync()
        except Exception as e:
            logger.exception("Updating the document index failed")
            _progress(error=str(e))
        else:
            if result["updated"] or result["removed"]:
                logger.info("Document index updated: %d file(s) indexed, %d removed, %d passages in total",
                            len(result["updated"]), len(result["removed"]), result["chunks"])
            _progress(chunks=result["chunks"], finished_at=datetime.now(timezone.utc).isoformat(), error=None)
        with _lock:
            if not _queued:
                _state.update(running=False, current=None)
                return
            _queued = False
            _state.update(done=0, total=0, current=None)


def status() -> Dict[str, Any]:
    with _lock:
        return {**_state, "empty": dict(_empty), "failed": dict(_failed)}


def documents_status() -> Dict[str, Any]:
    """The library as the app shows it: the files on disk and how many passages of each are indexed."""
    state = status()
    counts = {f["path"]: f["chunks"] for f in rag.indexed_files()}
    files = [
        {**f, "chunks": counts.get(f["path"], 0), "no_text": f["path"] in state["empty"],
         "error": state["failed"].get(f["path"])}
        for f in library.list_files()
    ]
    return {
        "files": files,
        "chunks": sum(f["chunks"] for f in files),
        "indexing": state["running"],
        "progress": {"done": state["done"], "total": state["total"], "current": state["current"]}
        if state["running"] else None,
        "last_indexed_at": state["finished_at"],
        "error": state["error"],
    }
