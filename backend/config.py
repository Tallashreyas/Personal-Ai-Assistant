"""Settings from environment variables, with <project_root>/.env as a fallback (see .env.example)."""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

project_root = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=project_root / ".env", override=False)  # real environment variables win


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    def __init__(self):
        # Optional OpenAI key (not required when using local LLM); lowercase name kept for old .env files
        self.openai_api_key = os.getenv("OPENAI_API_KEY") or os.getenv("openai_api_key")

        self.chroma_store = project_root / "chroma_store"

        self.ollama_api_url = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")
        self.ollama_model = os.getenv("OLLAMA_MODEL", "gemma:2b")
        self.ollama_timeout = float(os.getenv("OLLAMA_TIMEOUT", "120"))
        # Set OLLAMA_NUM_GPU=0 to force CPU-only inference; unset lets Ollama decide.
        num_gpu = os.getenv("OLLAMA_NUM_GPU")
        self.ollama_num_gpu = int(num_gpu) if num_gpu else None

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
