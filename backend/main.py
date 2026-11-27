import logging
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, StringConstraints

import store
from config import settings
from embeddings import get_model
from rag import answer_rag_question, hybrid_search

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load the embedding model and open Chroma now: no slow first request, config errors surface at startup.
    get_model()
    collection = store.get_collection()
    logger.info("Ready: %d chunks indexed; LLM %s at %s", collection.count(), settings.ollama_model, settings.ollama_api_url)
    yield


app = FastAPI(title="Personal AI Assistant", version="0.5.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    top_k: int = Field(default=8, ge=1, le=20)
    mode: Literal["rag", "llm"] = "rag"


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/chat")
def chat(body: ChatRequest):
    try:
        res = answer_rag_question(body.query, body.top_k, body.mode)
    except Exception as e:
        logger.exception("/chat failed")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "answer": res["answer"],
        "context": res["context"],
        "sources": res["sources"],
        "used_documents": res["used_documents"],
    }


if settings.enable_debug_endpoints:
    # Returns raw chunks of your documents: keep ENABLE_DEBUG_ENDPOINTS off unless debugging locally.
    @app.get("/debug/retrieve")
    def debug_retrieve(q: str, top_k: int = Query(5, ge=1, le=20)):
        try:
            return hybrid_search(q, top_k)
        except Exception as e:
            logger.exception("/debug/retrieve failed")
            raise HTTPException(status_code=500, detail=str(e)) from e
