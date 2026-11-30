"""Fakes for Chroma, the embedding model and Ollama so tests run without any of them."""
import uuid
from types import SimpleNamespace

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


class MemoryCollection:
    """A Chroma-like collection kept in memory, with the `where` filters the indexer uses."""

    def __init__(self, name, metadata):
        self.id, self.name, self.metadata = uuid.uuid4(), name, metadata
        self.rows = {}  # id -> (document, embedding, metadata)

    def add(self, ids, documents, embeddings, metadatas):
        assert len(ids) == len(documents) == len(embeddings) == len(metadatas)
        assert not any(v is None for m in metadatas for v in m.values()), "Chroma rejects None metadata"
        for i, d, e, m in zip(ids, documents, embeddings, metadatas):
            assert i not in self.rows, f"duplicate id {i}"
            self.rows[i] = (d, e, m)

    def _matching(self, where):
        return [i for i, (_, _, m) in self.rows.items() if all(m.get(k) == v for k, v in (where or {}).items())]

    def get(self, include=None, where=None):
        ids = self._matching(where)
        return {"ids": ids, "documents": [self.rows[i][0] for i in ids], "metadatas": [self.rows[i][2] for i in ids]}

    def delete(self, where):
        for i in self._matching(where):
            del self.rows[i]

    def count(self):
        return len(self.rows)

    def query(self, query_embeddings, n_results, include=None):
        ids = list(self.rows)[:n_results]
        return {"ids": [ids], "documents": [[self.rows[i][0] for i in ids]],
                "metadatas": [[self.rows[i][2] for i in ids]], "distances": [[0.3] * len(ids)]}


class MemoryClient:
    def __init__(self):
        self.collections = {}

    def list_collections(self):
        return list(self.collections.values())

    def get_collection(self, name):
        return self.collections[name]

    def create_collection(self, name, metadata):
        assert name not in self.collections
        self.collections[name] = MemoryCollection(name, metadata)
        return self.collections[name]

    def delete_collection(self, name):
        del self.collections[name]


@pytest.fixture
def library_root(tmp_path, monkeypatch):
    """An empty project folder (data/pdfs, data/notes) with an in-memory Chroma and a fake embedder.

    Returns .data (the data/ folder), .client (the MemoryClient) and .embedded (every batch of
    texts that was embedded, to check what was re-embedded).
    """
    from ingestion import run_ingestion
    import build_vector_store
    import indexer

    (tmp_path / "data" / "pdfs").mkdir(parents=True)
    (tmp_path / "data" / "notes").mkdir(parents=True)
    monkeypatch.setattr(run_ingestion, "get_project_root", lambda: tmp_path)
    client = MemoryClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    embedded = []

    def fake_embed(texts):
        embedded.append(list(texts))
        return [[float(len(t))] for t in texts]

    monkeypatch.setattr(indexer, "embed_texts", fake_embed)
    monkeypatch.setattr(build_vector_store, "embed_texts", fake_embed)
    monkeypatch.setattr(indexer, "_empty", {})
    monkeypatch.setattr(indexer, "_failed", {})
    return SimpleNamespace(data=tmp_path / "data", client=client, embedded=embedded)
