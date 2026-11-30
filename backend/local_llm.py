"""Ollama client: chat (whole reply or streamed), model warm-up and load status.

Why a first answer used to be slow: Ollama loads a model into memory on first use, and by
default unloads it after 5 idle minutes. warm_up() loads it before anyone asks, and every
request sends `keep_alive` so it stays loaded. The load options (num_ctx, num_gpu) are the
same on every request, including the warm-up: if they changed, Ollama would reload the model.
"""
import json
import logging
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

Message = Dict[str, str]  # {"role": "system" | "user" | "assistant", "content": "..."}

_client: Optional[httpx.Client] = None
_client_lock = threading.Lock()


def _get_client() -> httpx.Client:
    global _client
    with _client_lock:
        if _client is None:
            # The read timeout applies to each chunk, so a long streamed answer is fine.
            _client = httpx.Client(timeout=httpx.Timeout(settings.ollama_timeout, connect=5.0))
        return _client


# Added when an answer stops because it reached num_predict, so it doesn't just end mid-sentence.
CUT_OFF_NOTE = "\n\n*(This answer reached the length limit. Say \"continue\" for the rest.)*"


def _options(overrides: Optional[dict] = None) -> Dict[str, Any]:
    options: Dict[str, Any] = {
        "num_ctx": settings.ollama_num_ctx,
        "num_predict": settings.ollama_num_predict,
        "temperature": 0.7,
    }
    if settings.ollama_num_gpu is not None:
        options["num_gpu"] = settings.ollama_num_gpu
    options.update(overrides or {})
    return options


def _payload(messages: List[Message], options: Optional[dict], stream: bool) -> Dict[str, Any]:
    return {
        "model": settings.ollama_model,
        "messages": messages,
        "stream": stream,
        "options": _options(options),
        "keep_alive": settings.ollama_keep_alive,
    }


def _chat_url() -> str:
    return f"{settings.ollama_url}/api/chat"


def _not_running() -> RuntimeError:
    return RuntimeError(
        f"Ollama isn't running at {settings.ollama_url}. Open the Ollama app or run `ollama serve`, then try again."
    )


def _timed_out() -> RuntimeError:
    return RuntimeError(
        f"Ollama didn't answer within {settings.ollama_timeout:g}s (model {settings.ollama_model}). "
        "Increase OLLAMA_TIMEOUT or use a smaller model."
    )


def _http_error(response: httpx.Response) -> RuntimeError:
    try:
        detail = str(response.json().get("error") or response.text)
    except ValueError:
        detail = response.text
    if response.status_code == 404 and "model" in detail.lower():
        model = settings.ollama_model
        return RuntimeError(f"Model {model} isn't pulled. Run `ollama pull {model}`.")
    return RuntimeError(f"Ollama returned HTTP {response.status_code}: {detail[:300]}")


def chat(messages: List[Message], options: Optional[dict] = None) -> str:
    """The model's whole reply to `messages`. Raises RuntimeError with a fix-it message on failure."""
    try:
        response = _get_client().post(_chat_url(), json=_payload(messages, options, stream=False))
    except httpx.ConnectError as e:
        raise _not_running() from e
    except httpx.TimeoutException as e:
        raise _timed_out() from e
    if response.is_error:
        raise _http_error(response)
    _set_status("ready")
    data = response.json()
    text = str((data.get("message") or {}).get("content") or "").strip()
    return text + CUT_OFF_NOTE if text and data.get("done_reason") == "length" else text


def chat_stream(messages: List[Message], options: Optional[dict] = None) -> Iterator[str]:
    """The model's reply piece by piece, as Ollama generates it."""
    try:
        with _get_client().stream("POST", _chat_url(), json=_payload(messages, options, stream=True)) as response:
            if response.is_error:
                response.read()
                raise _http_error(response)
            _set_status("ready")
            for line in response.iter_lines():
                if not line.strip():
                    continue
                data = json.loads(line)
                if data.get("error"):
                    raise RuntimeError(f"Ollama error: {data['error']}")
                piece = (data.get("message") or {}).get("content") or ""
                if piece:
                    yield piece
                if data.get("done"):
                    if data.get("done_reason") == "length":
                        yield CUT_OFF_NOTE
                    return
    except httpx.ConnectError as e:
        raise _not_running() from e
    except httpx.TimeoutException as e:
        raise _timed_out() from e
    except httpx.HTTPError as e:
        raise RuntimeError(f"Lost the connection to Ollama: {e}") from e


def answer_with_ollama(prompt: str, options: Optional[dict] = None) -> str:
    """A one-off question without conversation history (used by scripts/check_ollama.py)."""
    return chat([{"role": "user", "content": prompt}], options)


# --- Warm-up and status -------------------------------------------------------------------

_status: Dict[str, Optional[str]] = {"state": "idle", "detail": None}
_status_lock = threading.Lock()


def _set_status(state: str, detail: Optional[str] = None) -> None:
    with _status_lock:
        _status.update(state=state, detail=detail)


def warm_up() -> float:
    """Load the model into memory now (a chat request without messages does only that).

    Returns the seconds it took. Raises RuntimeError like chat() does.
    """
    started = time.monotonic()
    payload = {
        "model": settings.ollama_model,
        "messages": [],
        "options": _options(),
        "keep_alive": settings.ollama_keep_alive,
    }
    try:
        response = _get_client().post(_chat_url(), json=payload)
    except httpx.ConnectError as e:
        raise _not_running() from e
    except httpx.TimeoutException as e:
        raise _timed_out() from e
    if response.is_error:
        raise _http_error(response)
    return time.monotonic() - started


def start_warm_up() -> bool:
    """Run warm_up() in a background thread. Returns False if one is already running."""
    with _status_lock:
        if _status["state"] == "loading":
            return False
        _status.update(state="loading", detail=None)
    threading.Thread(target=_warm_up_in_background, name="ollama-warm-up", daemon=True).start()
    return True


def _warm_up_in_background() -> None:
    try:
        seconds = warm_up()
    except Exception as e:  # reported by llm_status(); the next request or warm-up tries again
        logger.warning("Could not load %s: %s", settings.ollama_model, e)
        _set_status("error", str(e))
    else:
        logger.info("Model %s is loaded and ready (took %.1fs)", settings.ollama_model, seconds)
        _set_status("ready")


def _is_configured_model(name: str) -> bool:
    def canonical(model: str) -> str:
        return model if ":" in model else f"{model}:latest"

    return bool(name) and canonical(name) == canonical(settings.ollama_model)


def llm_status() -> Dict[str, Optional[str]]:
    """{"model", "state", "detail"}. state is one of:

    ready (in memory), loading, not_loaded, offline (Ollama unreachable), error (e.g. model not pulled).
    """
    with _status_lock:
        state, detail = _status["state"], _status["detail"]
    result = {"model": settings.ollama_model, "state": state, "detail": detail}
    if state == "loading":
        return result
    try:
        response = _get_client().get(f"{settings.ollama_url}/api/ps", timeout=3.0)
        response.raise_for_status()
        running = response.json().get("models") or []
    except (httpx.HTTPError, ValueError):
        return {**result, "state": "offline", "detail": str(_not_running())}
    if any(_is_configured_model(m.get("name", "")) or _is_configured_model(m.get("model", "")) for m in running):
        return {**result, "state": "ready", "detail": None}
    if state == "error":
        return result
    return {**result, "state": "not_loaded", "detail": None}
