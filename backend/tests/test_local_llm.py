import httpx
import pytest

import local_llm
from config import settings


@pytest.fixture
def ollama(monkeypatch):
    """Route local_llm's client through a handler: install(handler) -> list of request payloads."""

    def install(handler):
        requests = []

        def record(request):
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(local_llm, "_client", httpx.Client(transport=httpx.MockTransport(record)))
        return requests

    return install


def test_returns_stripped_response_and_merges_options(ollama, monkeypatch):
    monkeypatch.setattr(settings, "ollama_num_gpu", None)
    requests = ollama(lambda r: httpx.Response(200, json={"response": "  hi there \n"}))

    assert local_llm.answer_with_ollama("p", options={"temperature": 0.2}) == "hi there"

    body = requests[0].read().decode()
    assert '"temperature":0.2' in body.replace(" ", "")
    assert "gpu" not in body  # the bogus "gpu": False option is gone


def test_connection_refused_says_start_ollama(ollama):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    ollama(refuse)

    with pytest.raises(RuntimeError, match="isn't running at .*ollama serve"):
        local_llm.answer_with_ollama("p")


def test_missing_model_says_pull_it(ollama, monkeypatch):
    monkeypatch.setattr(settings, "ollama_model", "gemma:2b")
    ollama(lambda r: httpx.Response(404, json={"error": "model 'gemma:2b' not found"}))

    with pytest.raises(RuntimeError, match=r"ollama pull gemma:2b"):
        local_llm.answer_with_ollama("p")


def test_timeout_names_the_setting(ollama):
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    ollama(slow)

    with pytest.raises(RuntimeError, match="OLLAMA_TIMEOUT"):
        local_llm.answer_with_ollama("p")
