"""Check that Ollama is reachable and the configured model answers.

Run from backend/:  python -m scripts.check_ollama
"""
from config import settings
from local_llm import answer_with_ollama

if __name__ == "__main__":
    print(f"Asking {settings.ollama_model} at {settings.ollama_api_url} ...")
    print("Reply:", answer_with_ollama("Respond with only the word: wired", {"temperature": 0}))
