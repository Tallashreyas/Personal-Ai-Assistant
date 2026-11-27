import httpx
import json
import subprocess
from config import settings


def answer_with_ollama(prompt: str, options: dict | None = None) -> str:
    """
    Call Ollama HTTP API (preferred) and fallback to CLI if needed.
    Raises RuntimeError on failure so callers can return structured HTTP errors.
    """
    api_url = getattr(settings, "ollama_api_url", "http://localhost:11434/api/generate")
    model = getattr(settings, "ollama_model", "gemma:2b")

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.7,
            "num_predict": 600,
            "gpu": False,
            **(options or {}),
        }
    }

    # Try HTTP API first
    try:
        with httpx.Client(timeout=120.0) as client:
            response = client.post(api_url, json=payload)
            response.raise_for_status()
            result = response.json()
            # Ollama HTTP API returns `response` field by convention
            answer = result.get("response") or result.get("text") or ""
            answer = str(answer).strip()
            return answer
    except Exception as http_exc:
        # Attempt CLI fallback if available
        try:
            OLLAMA_PATH = r"C:\Users\TALLA SHREYAS\AppData\Local\Programs\Ollama\ollama.exe"
            proc = subprocess.run(
                [OLLAMA_PATH, "run", model, prompt],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout.strip()
            # If CLI exists but failed, include both errors
            raise RuntimeError(f"Ollama HTTP error: {http_exc}; CLI stderr: {proc.stderr}")
        except FileNotFoundError:
            raise RuntimeError(f"Ollama not available (HTTP error: {http_exc}). Start Ollama daemon or set OLLAMA_API_URL to a reachable endpoint.")
        except subprocess.TimeoutExpired:
            raise RuntimeError("Ollama CLI timed out")
        except Exception as cli_exc:
            raise RuntimeError(f"Ollama HTTP error: {http_exc}; CLI fallback error: {cli_exc}")
