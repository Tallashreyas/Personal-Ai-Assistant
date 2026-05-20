import httpx
import json

OLLAMA_API_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "gemma:2b"  # Use a smaller CPU-capable model on machines without CUDA


def answer_with_ollama(prompt: str) -> str:
    """
    Use Ollama HTTP API instead of CLI for better performance.
    This is faster because it reuses connections and doesn't spawn processes.
    """
    try:
        with httpx.Client(timeout=120.0) as client:
            response = client.post(
                OLLAMA_API_URL,
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.7,
                        "num_predict": 600,  # Allow longer answers
                        "gpu": False,
                    }
                }
            )
            response.raise_for_status()
            result = response.json()
            answer = result.get("response", "").strip()

            # Clean up common conversational prefixes
            prefixes_to_remove = [
                "a summary of the relevant information in the context:",
                "sure, here's",
                "here's",
                "the answer is",
                "based on",
                "according to",
                "the context",
                "the notes",
            ]

            answer_lower = answer.lower()
            for prefix in prefixes_to_remove:
                if answer_lower.startswith(prefix):
                    # Remove prefix and any following colon/punctuation
                    answer = answer[len(prefix):].lstrip(": ,").strip()
                    # Capitalize first letter
                    if answer:
                        answer = answer[0].upper() + answer[1:] if len(answer) > 1 else answer.upper()
                    break

            return answer
    except httpx.RequestError as e:
        # Fallback to CLI if API is not available
        import subprocess
        OLLAMA_PATH = r"C:\Users\TALLA SHREYAS\AppData\Local\Programs\Ollama\ollama.exe"
        result = subprocess.run(
            [OLLAMA_PATH, "run", OLLAMA_MODEL, prompt],
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        return result.stdout.strip()
