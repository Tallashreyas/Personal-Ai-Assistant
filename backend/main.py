import json
import logging
from contextlib import asynccontextmanager
from typing import Annotated, Any, AsyncIterator, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

import indexer
import library
import local_llm
import rag
import store
from config import settings
from embeddings import get_model
from rag import answer_rag_question, hybrid_search

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # otherwise every status check to Ollama is logged
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load everything a first question would otherwise wait for. The LLM loads in the background
    # (inside Ollama) while the embedding model and the document index load here.
    if settings.warmup_on_start:
        local_llm.start_warm_up()
    get_model().encode(["warm-up"])  # the first encode is slower than the rest
    chunks = store.chunk_count()
    if chunks:
        hybrid_search("warm-up", 1)  # opens the vector index and caches the keyword corpus
    # Index files added to data/ while the backend was off (only new or changed files are embedded).
    indexer.start_sync()
    logger.info("Ready: %d chunks indexed; model %s at %s", chunks, settings.ollama_model, settings.ollama_url)
    yield


app = FastAPI(title="Personal AI Assistant", version="0.7.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatTurn(BaseModel):
    """One earlier message of the conversation."""

    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=20000)]
    used_documents: Optional[bool] = None  # assistant turns: whether the answer came from the documents


class Profile(BaseModel):
    """What the user saved about themselves in the app; added to every conversation."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    about: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    length: Literal["concise", "balanced", "detailed"] = "balanced"  # how long answers should usually be


class ChatRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    top_k: int = Field(default=8, ge=1, le=20)
    mode: Literal["rag", "llm"] = "rag"
    history: List[ChatTurn] = Field(default_factory=list, max_length=200)
    profile: Optional[Profile] = None

    def memory(self) -> Dict[str, Any]:
        return {
            "history": [turn.model_dump() for turn in self.history],
            "profile": self.profile.model_dump() if self.profile else None,
        }


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/chat")
def chat(body: ChatRequest):
    try:
        res = answer_rag_question(body.query, body.top_k, body.mode, **body.memory())
    except Exception as e:
        logger.exception("/chat failed")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "answer": res["answer"],
        "context": res["context"],
        "sources": res["sources"],
        "used_documents": res["used_documents"],
    }


def _event(event: Dict[str, Any]) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


async def _answer_events(prepared: rag.Prepared, request: Request) -> AsyncIterator[str]:
    yield _event({"type": "meta", "mode": prepared.mode, "used_documents": prepared.used_documents,
                  "sources": prepared.sources})
    pieces = rag.generate_stream(prepared)
    try:
        while True:
            # Stop (or a closed tab) ends the answer here. Closing `pieces` closes the connection
            # to Ollama, which stops generating; otherwise it would finish the whole answer and
            # keep the model busy while the next question waits.
            if await request.is_disconnected():
                return
            piece = await run_in_threadpool(next, pieces, None)
            if piece is None:
                break
            yield _event({"type": "token", "text": piece})
    except Exception as e:  # the response has already started, so a failure becomes an event
        logger.warning("/chat/stream: %s", e)
        yield _event({"type": "error", "detail": str(e)})
        return
    finally:
        pieces.close()
    yield _event({"type": "done"})


@app.post("/chat/stream")
async def chat_stream(body: ChatRequest, request: Request):
    """Same request as /chat; the answer arrives as newline-delimited JSON events while it is written:
    {"type": "meta", "mode", "used_documents", "sources"}, then {"type": "token", "text"} for each
    piece, then {"type": "done"} or {"type": "error", "detail"}."""
    try:
        prepared = await run_in_threadpool(rag.prepare, body.query, body.top_k, body.mode, **body.memory())
    except Exception as e:
        logger.exception("/chat/stream failed")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return StreamingResponse(_answer_events(prepared, request), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})


@app.get("/status")
def status():
    """For the UI: whether the model is loaded, and the library with what is indexed."""
    try:
        documents = indexer.documents_status()
    except Exception as e:
        logger.exception("Could not read the document library")
        documents = {"files": [], "chunks": 0, "indexing": False, "progress": None, "last_indexed_at": None,
                     "error": str(e)}
    return {"llm": local_llm.llm_status(), "documents": documents, "assistant_name": settings.assistant_name}


@app.post("/warmup")
def warmup():
    """Load the model into memory in the background; the UI calls this when it opens."""
    return {"started": local_llm.start_warm_up()}


@app.post("/documents/reindex", status_code=202)
def reindex_documents():
    """Bring the index up to date with data/notes and data/pdfs, in the background.

    Only new and changed files are embedded; files that were removed are dropped from the index.
    """
    return {"started": indexer.start_sync()}


_TOO_LARGE = f"That file is larger than {library.MAX_UPLOAD_BYTES // (1024 * 1024)} MB."


@app.post("/documents", status_code=201)
async def add_document(request: Request, response: Response, name: str = Query(..., min_length=1, max_length=255)):
    """Add a file to the library and index it. The request body is the file itself (no form encoding).

    Adding a file that is already in the library (same name, same bytes) changes nothing: 200 with
    "existing": true instead of 201.
    """
    try:
        library.safe_filename(name)
    except ValueError as e:
        raise HTTPException(status_code=415, detail=str(e)) from e
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > library.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=_TOO_LARGE)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > library.MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=_TOO_LARGE)
    if not data:
        raise HTTPException(status_code=400, detail="That file is empty.")
    existing = await run_in_threadpool(library.find_copy, name, bytes(data))
    if existing is not None:
        response.status_code = 200
        return {"path": existing, "existing": True}
    path = await run_in_threadpool(library.save, name, bytes(data))
    indexer.start_sync()
    return {"path": path, "existing": False}


@app.delete("/documents")
def remove_document(path: str = Query(..., min_length=1, max_length=500)):
    """Take a file out of the library: it is moved to data/removed/ and dropped from the index."""
    try:
        removed = library.remove(path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=f"{path} isn't in your library.") from e
    indexer.start_sync()
    return {"removed": removed, "moved_to": "data/removed"}


if settings.enable_debug_endpoints:
    # Returns raw chunks of your documents: keep ENABLE_DEBUG_ENDPOINTS off unless debugging locally.
    @app.get("/debug/retrieve")
    def debug_retrieve(q: str, top_k: int = Query(5, ge=1, le=20)):
        try:
            return hybrid_search(q, top_k)
        except Exception as e:
            logger.exception("/debug/retrieve failed")
            raise HTTPException(status_code=500, detail=str(e)) from e
