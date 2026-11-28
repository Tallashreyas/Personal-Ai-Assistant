"""Fakes for Chroma, the embedding model and Ollama so tests run without any of them."""
import uuid

import pytest

import rag
import store
from config import settings


@pytest.fixture(autouse=True)
def default_settings(monkeypatch):
    """Pin tunables so a local .env can't change test results."""
    monkeypatch.setattr(settings, "rag_max_distance", 0.7)
    monkeypatch.setattr(settings, "rag_context_chars", 4000)
    monkeypatch.setattr(settings, "embedding_model", "all-mpnet-base-v2")


class FakeCollection:
    """Mimics the parts of a Chroma collection that the app uses.

    `ranking` is the semantic order (best first) with cosine distances that query() returns.
    """

    def __init__(self, docs, ranking=None):
        self.id = uuid.uuid4()
        self.metadata = {"hnsw:space": "cosine"}
        self.docs = docs  # {id: (text, metadata)}
        self.ranking = ranking or [(doc_id, 0.3) for doc_id in docs]
        self.get_calls = 0
        self.last_n_results = None

    def count(self):
        return len(self.docs)

    def get(self, include=None):
        self.get_calls += 1
        ids = list(self.docs)
        return {
            "ids": ids,
            "documents": [self.docs[i][0] for i in ids],
            "metadatas": [self.docs[i][1] for i in ids],
        }

    def query(self, query_embeddings, n_results, include=None):
        self.last_n_results = n_results
        top = self.ranking[:n_results]
        # Chroma returns one nested list per query embedding.
        return {
            "ids": [[i for i, _ in top]],
            "documents": [[self.docs[i][0] for i, _ in top]],
            "metadatas": [[self.docs[i][1] for i, _ in top]],
            "distances": [[d for _, d in top]],
        }


@pytest.fixture
def fake_store(monkeypatch):
    """Install a FakeCollection; call the returned function with docs/ranking."""

    def install(docs, ranking=None):
        collection = FakeCollection(docs, ranking)
        monkeypatch.setattr(store, "get_collection", lambda: collection)
        monkeypatch.setattr(store, "embed_texts", lambda texts: [[0.0] for _ in texts])
        return collection

    return install


@pytest.fixture
def fake_llm(monkeypatch):
    """Make the model reply `answer` (streamed as `pieces` if given); returns the recorded calls.

    Each call is {"messages", "options", "prompt"}; "prompt" is the last (current) user message.
    """

    def install(answer, pieces=None):
        calls = []

        def record(messages, options):
            calls.append({"messages": messages, "options": options, "prompt": messages[-1]["content"]})

        def fake_chat(messages, options=None):
            record(messages, options)
            return answer

        def fake_stream(messages, options=None):
            record(messages, options)
            yield from (pieces if pieces is not None else [answer] if answer else [])

        monkeypatch.setattr(rag, "chat", fake_chat)
        monkeypatch.setattr(rag, "chat_stream", fake_stream)
        return calls

    return install
