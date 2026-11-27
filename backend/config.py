from dotenv import load_dotenv
import os
from pathlib import Path

# Load .env from project root
project_root = Path(__file__).resolve().parents[1]
env_file = project_root / ".env"
load_dotenv(dotenv_path=str(env_file), override=True)

class Settings:
    def __init__(self):
        # Optional OpenAI key (not required when using local LLM)
        self.openai_api_key = os.getenv("openai_api_key")

        # Vector DB defaults
        self.vector_db = "chroma"
        self.chroma_store = project_root / "chroma_store"
        # Ollama/local LLM settings
        self.ollama_api_url = os.getenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")
        self.ollama_model = os.getenv("OLLAMA_MODEL", "gemma:2b")
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "all-mpnet-base-v2")

# Singleton settings object we actually use
settings = Settings()

# Friendly notice (no hard crash) if OpenAI key is missing
if not settings.openai_api_key:
    print("config: openai_api_key not set (using local LLM / Ollama) ✅")
else:
    print("config loaded with OpenAI key ✅")
