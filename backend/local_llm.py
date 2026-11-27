from typing import Optional

import httpx

from config import settings

_client: Optional[httpx.Client] = None


def _get_client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=settings.ollama_timeout)
    return _client


def answer_with_ollama(prompt: str, options: Optional[dict] = None) -> str:
    """Generate a completion with the Ollama HTTP API.

    `options` are merged over the defaults (e.g. {"temperature": 0.2}).
    Raises RuntimeError with an actionable message when Ollama can't answer.
    """
    url, model = settings.ollama_api_url, settings.ollama_model
    merged = {"temperature": 0.7, "num_predict": 600}
    if settings.ollama_num_gpu is not None:
        merged["num_gpu"] = settings.ollama_num_gpu
    merged.update(options or {})
    payload = {"model": model, "prompt": prompt, "stream": False, "options": merged}

    try:
        response = _get_client().post(url, json=payload)
    except httpx.ConnectError as e:
        raise RuntimeError(f"Ollama isn't running at {url}. Start it with `ollama serve`.") from e
    except httpx.TimeoutException as e:
        raise RuntimeError(
            f"Ollama didn't answer within {settings.ollama_timeout:g}s (model {model}). "
            "Increase OLLAMA_TIMEOUT or use a smaller model."
        ) from e

    if response.status_code == 404:
        raise RuntimeError(f"Model {model} isn't pulled. Run `ollama pull {model}`.")
    if response.is_error:
        raise RuntimeError(f"Ollama returned HTTP {response.status_code}: {response.text[:300]}")
    return str(response.json().get("response") or "").strip()
