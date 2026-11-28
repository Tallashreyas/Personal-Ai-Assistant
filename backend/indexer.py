"""Re-index documents inside the running backend (the Re-index button in the app).

Running the rebuild in the server process means only one process ever writes to the Chroma
store; running `python reindex.py` next to a running backend is what can corrupt or empty it.
"""
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict

import build_vector_store
from ingestion.run_ingestion import run_ingestion

logger = logging.getLogger(__name__)

_state: Dict[str, Any] = {"running": False, "error": None, "finished_at": None, "chunks": None}
_lock = threading.Lock()


def start_reindex() -> bool:
    """Parse data/ and rebuild the index in a background thread. False if one is already running."""
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, error=None)
    threading.Thread(target=_reindex, name="reindex", daemon=True).start()
    return True


def _reindex() -> None:
    try:
        records = run_ingestion()
        chunks = build_vector_store.build(records)
    except Exception as e:
        logger.exception("Re-indexing failed")
        with _lock:
            _state.update(running=False, error=str(e))
    else:
        logger.info("Re-indexed documents: %d chunks", chunks)
        with _lock:
            _state.update(running=False, chunks=chunks, finished_at=datetime.now(timezone.utc).isoformat())


def status() -> Dict[str, Any]:
    with _lock:
        return dict(_state)
