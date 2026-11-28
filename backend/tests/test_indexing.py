import json
import logging
import time

import pytest

import build_vector_store
import indexer
import store
from config import settings
from ingestion import run_ingestion


def test_ingestion_stores_source_path_relative_to_data(tmp_path, monkeypatch):
    (tmp_path / "data" / "notes" / "sub").mkdir(parents=True)
    (tmp_path / "data" / "notes" / "sub" / "a.txt").write_text("Alpha beta. Gamma delta.", encoding="utf-8")
    monkeypatch.setattr(run_ingestion, "get_project_root", lambda: tmp_path)

    returned = run_ingestion.run_ingestion()

    records = json.loads((tmp_path / "data" / "index_raw.json").read_text(encoding="utf-8"))
    assert returned == records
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

    def get_collection(self, name):
        return self.collections[name]


RECORDS = [
    {"doc_id": f"data/notes/n.txt_chunk_{i}", "text": f"t{i}", "source_path": "notes/n.txt",
     "source_type": "note", "chunk_index": i, "ingested_at": "2026-01-01T00:00:00+00:00"}
    for i in range(1201)
]


def test_build_is_a_full_rebuild_in_batches(monkeypatch):
    client = FakeClient({store.COLLECTION_NAME: FakeCollection({"hnsw:space": "cosine"}, count=7)})
    monkeypatch.setattr(build_vector_store, "refuse_if_backend_running", lambda: None)
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(build_vector_store, "load_index", lambda: RECORDS)
    monkeypatch.setattr(build_vector_store, "embed_texts", lambda texts: [[0.0] for _ in texts])

    build_vector_store.main()

    assert client.deleted == [store.COLLECTION_NAME]
    collection = client.collections[store.COLLECTION_NAME]
    assert collection.metadata == {"hnsw:space": "cosine", "embedding_model": settings.embedding_model}
    assert [len(batch) for batch in collection.added] == [500, 500, 201]


def test_failed_embedding_keeps_the_old_index(monkeypatch):
    old = FakeCollection({"hnsw:space": "cosine"}, count=7)
    client = FakeClient({store.COLLECTION_NAME: old})
    monkeypatch.setattr(store, "get_client", lambda: client)

    def no_model(texts):
        raise OSError("Can't download all-mpnet-base-v2: no internet")

    monkeypatch.setattr(build_vector_store, "embed_texts", no_model)

    with pytest.raises(OSError):
        build_vector_store.build(RECORDS)

    assert client.deleted == [] and client.collections[store.COLLECTION_NAME] is old


def test_command_line_rebuild_refuses_while_the_backend_runs(monkeypatch):
    import httpx

    monkeypatch.setattr(httpx, "get", lambda url, timeout: httpx.Response(200))
    monkeypatch.setattr("sys.argv", ["reindex.py"])
    with pytest.raises(SystemExit, match="Re-index in the app"):
        build_vector_store.refuse_if_backend_running()

    monkeypatch.setattr("sys.argv", ["reindex.py", "--force"])
    build_vector_store.refuse_if_backend_running()  # no exit

    def refused(url, timeout):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", refused)
    monkeypatch.setattr("sys.argv", ["reindex.py"])
    build_vector_store.refuse_if_backend_running()  # backend not running: go ahead


def test_looking_up_a_missing_collection_does_not_create_it(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)

    assert store.get_collection() is None
    assert store.chunk_count() == 0
    assert store.query_documents("anything")["ids"] == [[]]
    assert client.collections == {}


def test_embedding_model_mismatch_is_logged(monkeypatch, caplog):
    built = FakeCollection({"hnsw:space": "cosine", "embedding_model": "all-MiniLM-L6-v2"}, count=3)
    monkeypatch.setattr(store, "get_client", lambda: FakeClient({store.COLLECTION_NAME: built}))

    with caplog.at_level(logging.ERROR):
        store.get_collection()

    assert "all-MiniLM-L6-v2" in caplog.text
    assert "Re-index" in caplog.text


def _wait_until_idle():
    for _ in range(100):
        if not indexer.status()["running"]:
            return
        time.sleep(0.02)
    raise AssertionError("re-index did not finish")


def test_reindex_runs_ingestion_and_build_in_the_server_process(monkeypatch):
    monkeypatch.setattr(indexer, "run_ingestion", lambda: RECORDS[:3])
    built = []
    monkeypatch.setattr(indexer.build_vector_store, "build", lambda records: built.append(records) or len(records))

    assert indexer.start_reindex() is True
    _wait_until_idle()

    assert built == [RECORDS[:3]]
    status = indexer.status()
    assert status["chunks"] == 3 and status["error"] is None and status["finished_at"]


def test_reindex_reports_failures(monkeypatch):
    def broken():
        raise ValueError("Unsupported file type")

    monkeypatch.setattr(indexer, "run_ingestion", broken)

    assert indexer.start_reindex() is True
    _wait_until_idle()

    assert indexer.status()["error"] == "Unsupported file type"
