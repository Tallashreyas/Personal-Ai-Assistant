import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)  # no `with`: the lifespan (model + Chroma loading) does not run


@pytest.fixture
def fake_rag(monkeypatch):
    calls = []

    def fake(query, top_k, mode):
        calls.append((query, top_k, mode))
        return {"answer": "ans", "context": "ctx", "sources": [{"source_path": "notes/a.txt"}], "used_documents": True}

    monkeypatch.setattr(main, "answer_rag_question", fake)
    return calls


def test_health_is_unchanged():
    assert client.get("/health").json() == {"status": "ok"}


def test_chat_contract_and_defaults(fake_rag):
    response = client.post("/chat", json={"query": "  What is caching?  "})

    assert response.status_code == 200
    assert response.json() == {"answer": "ans", "context": "ctx", "sources": [{"source_path": "notes/a.txt"}], "used_documents": True}
    assert fake_rag == [("What is caching?", 8, "rag")]  # stripped, default top_k and mode


def test_chat_accepts_the_frontend_payload(fake_rag):
    assert client.post("/chat", json={"query": "q", "top_k": 3, "mode": "llm"}).status_code == 200
    assert fake_rag == [("q", 3, "llm")]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"query": ""},
        {"query": "   "},
        {"query": "x" * 2001},
        {"query": "q", "top_k": 0},
        {"query": "q", "top_k": 21},
        {"query": "q", "mode": "chat"},
    ],
)
def test_chat_rejects_invalid_requests(fake_rag, payload):
    assert client.post("/chat", json=payload).status_code == 422
    assert fake_rag == []


def test_chat_errors_return_500_with_detail(monkeypatch):
    def boom(*args):
        raise RuntimeError("Ollama isn't running at http://localhost:11434/api/generate.")

    monkeypatch.setattr(main, "answer_rag_question", boom)

    response = client.post("/chat", json={"query": "q"})

    assert response.status_code == 500
    assert "isn't running" in response.json()["detail"]


def test_debug_endpoint_is_off_by_default():
    assert client.get("/debug/retrieve", params={"q": "x"}).status_code == 404
