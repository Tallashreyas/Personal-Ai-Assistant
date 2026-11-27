import json
import logging

import build_vector_store
import store
from config import settings
from ingestion import run_ingestion


def test_ingestion_stores_source_path_relative_to_data(tmp_path, monkeypatch):
    (tmp_path / "data" / "notes" / "sub").mkdir(parents=True)
    (tmp_path / "data" / "notes" / "sub" / "a.txt").write_text("Alpha beta. Gamma delta.", encoding="utf-8")
    monkeypatch.setattr(run_ingestion, "get_project_root", lambda: tmp_path)

    run_ingestion.run_ingestion()

    records = json.loads((tmp_path / "data" / "index_raw.json").read_text(encoding="utf-8"))
    assert [r["source_path"] for r in records] == ["notes/sub/a.txt"]
    assert records[0]["doc_id"] == "data/notes/sub/a.txt_chunk_0"
    assert records[0]["source_type"] == "note"


class FakeCollection:
    def __init__(self, metadata, count=0):
        self.metadata = metadata
        self.added = []
        self._count = count

    def add(self, ids, documents, embeddings, metadatas):
        assert len(ids) == len(documents) == len(embeddings) == len(metadatas)
        self.added.append(ids)

    def count(self):
        return self._count or sum(len(b) for b in self.added)


class FakeClient:
    def __init__(self, existing=None):
        self.collections = dict(existing or {})
        self.deleted = []

    def list_collections(self):
        return [type("C", (), {"name": name})() for name in self.collections]

    def delete_collection(self, name):
        del self.collections[name]
        self.deleted.append(name)

    def create_collection(self, name, metadata):
        assert name not in self.collections
        self.collections[name] = FakeCollection(metadata)
        return self.collections[name]

    def get_or_create_collection(self, name, metadata):
        return self.collections.setdefault(name, FakeCollection(metadata))


def test_build_is_a_full_rebuild_in_batches(monkeypatch):
    client = FakeClient({store.COLLECTION_NAME: FakeCollection({"hnsw:space": "cosine"}, count=7)})
    records = [
        {"doc_id": f"data/notes/n.txt_chunk_{i}", "text": f"t{i}", "source_path": "notes/n.txt",
         "source_type": "note", "chunk_index": i, "ingested_at": "2026-01-01T00:00:00+00:00"}
        for i in range(1201)
    ]
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(build_vector_store, "load_index", lambda: records)
    monkeypatch.setattr(build_vector_store, "embed_texts", lambda texts: [[0.0] for _ in texts])

    build_vector_store.main()

    assert client.deleted == [store.COLLECTION_NAME]
    collection = client.collections[store.COLLECTION_NAME]
    assert collection.metadata == {"hnsw:space": "cosine", "embedding_model": settings.embedding_model}
    assert [len(batch) for batch in collection.added] == [500, 500, 201]


def test_embedding_model_mismatch_is_logged(monkeypatch, caplog):
    built = FakeCollection({"hnsw:space": "cosine", "embedding_model": "all-MiniLM-L6-v2"}, count=3)
    monkeypatch.setattr(store, "get_client", lambda: FakeClient({store.COLLECTION_NAME: built}))

    with caplog.at_level(logging.ERROR):
        store.get_collection()

    assert "all-MiniLM-L6-v2" in caplog.text
    assert "build_vector_store.py" in caplog.text
