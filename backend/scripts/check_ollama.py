"""Check that Ollama is reachable, how long loading the model takes, and that it answers.

Run from backend/:  python -m scripts.check_ollama
"""
import time

from config import settings
from local_llm import answer_with_ollama, warm_up

if __name__ == "__main__":
    print(f"Loading {settings.ollama_model} at {settings.ollama_url} (keep_alive={settings.ollama_keep_alive}) ...")
    print(f"Loaded in {warm_up():.1f}s (fast if it was already in memory)")
    started = time.monotonic()
    reply = answer_with_ollama("Respond with only the word: wired", {"temperature": 0})
    print(f"Reply: {reply!r} in {time.monotonic() - started:.1f}s")
