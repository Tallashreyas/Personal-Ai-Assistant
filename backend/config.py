"""Settings from environment variables, with <project_root>/.env as a fallback (see .env.example)."""
import logging
import os
from pathlib import Path
from typing import Union

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

project_root = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=project_root / ".env", override=False)  # real environment variables win


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _ollama_url() -> str:
    """Base URL of the Ollama server, e.g. http://localhost:11434.

    OLLAMA_API_URL from older .env files (".../api/generate") still works: the /api/... part is dropped.
    """
    url = (os.getenv("OLLAMA_URL") or os.getenv("OLLAMA_API_URL") or "http://localhost:11434").strip().rstrip("/")
    marker = url.find("/api")
    return url[:marker] if marker != -1 else url


def _keep_alive(value: str) -> Union[int, float, str]:
    """Ollama takes a duration ("30m", "2h") or a number of seconds; a negative number keeps the model loaded."""
    value = value.strip()
    for cast in (int, float):
        try:
            return cast(value)
        except ValueError:
            pass
    return value


class Settings:
    def __init__(self):
        # Optional OpenAI key (not required when using local LLM); lowercase name kept for old .env files
        self.openai_api_key = os.getenv("OPENAI_API_KEY") or os.getenv("openai_api_key")

        self.chroma_store = project_root / "chroma_store"

        self.ollama_url = _ollama_url()
        self.ollama_model = os.getenv("OLLAMA_MODEL", "gemma:2b")
        self.ollama_timeout = float(os.getenv("OLLAMA_TIMEOUT", "120"))
        # How long Ollama keeps the model in memory after a request. Loading the model is what
        # makes a "first" answer slow, and Ollama's own default unloads it after 5 idle minutes.
        self.ollama_keep_alive = _keep_alive(os.getenv("OLLAMA_KEEP_ALIVE", "30m"))
        # Context window in tokens: room for the instructions, chat history, document excerpts and the answer.
        self.ollama_num_ctx = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
        # Longest answer, in tokens; "detailed" answers (asked for, or chosen in Memory) may use more.
        self.ollama_num_predict = int(os.getenv("OLLAMA_NUM_PREDICT", "1024"))
        self.ollama_num_predict_detailed = int(os.getenv("OLLAMA_NUM_PREDICT_DETAILED", "2048"))
        # Set OLLAMA_NUM_GPU=0 to force CPU-only inference; unset lets Ollama decide.
        num_gpu = os.getenv("OLLAMA_NUM_GPU")
        self.ollama_num_gpu = int(num_gpu) if num_gpu else None
        # Load the model into memory when the backend starts, so the first question doesn't wait for it.
        self.warmup_on_start = _env_bool("WARMUP_ON_START", True)

        # Optional name the assistant introduces itself with.
        self.assistant_name = os.getenv("ASSISTANT_NAME", "").strip()
        # Characters of earlier conversation sent with each message (the assistant's short-term memory).
        self.chat_history_chars = int(os.getenv("CHAT_HISTORY_CHARS", "8000"))

        self.embedding_model = os.getenv("EMBEDDING_MODEL", "all-mpnet-base-v2")

        # Chunks farther than this cosine distance (and without keyword hits) are not used.
        self.rag_max_distance = float(os.getenv("RAG_MAX_DISTANCE", "0.70"))
        self.rag_context_chars = int(os.getenv("RAG_CONTEXT_CHARS", "4000"))

        self.cors_origins = [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:3000",
            ).split(",")
            if origin.strip()
        ]
        self.enable_debug_endpoints = _env_bool("ENABLE_DEBUG_ENDPOINTS")


settings = Settings()

if not settings.openai_api_key:
    logger.info("OpenAI API key not set; using the local LLM (Ollama).")
