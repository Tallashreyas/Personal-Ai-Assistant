"""Keeping the index in step with data/: only new or changed files are embedded."""
import threading
import time
import zipfile

import indexer
import store
from config import settings


def write(root, rel, text):
    path = root.data / rel
    path.write_text(text, encoding="utf-8")
    return path


def chunks_of(root, rel):
    collection = root.client.collections[store.COLLECTION_NAME]
    return [m for (_, _, m) in collection.rows.values() if m["source_path"] == rel]


def test_first_sync_builds_the_index_with_hashes_and_pages(library_root, monkeypatch):
    from ingestion import parsers

    write(library_root, "notes/system.md", "System design notes. Caching stores results.")
    (library_root.data / "pdfs" / "lecture.pdf").write_bytes(b"%PDF fake")
    monkeypatch.setattr(parsers, "read_pdf_pages", lambda path: [(1, "Chain rule."), (2, ""), (3, "Gradients.")])

    result = indexer.sync()

    collection = library_root.client.collections[store.COLLECTION_NAME]
    assert collection.metadata["embedding_model"] == settings.embedding_model
    assert result["chunks"] == 3 and sorted(result["updated"]) == ["notes/system.md", "pdfs/lecture.pdf"]
    assert [m["page"] for m in chunks_of(library_root, "pdfs/lecture.pdf")] == [1, 3]
    assert all(meta["file_hash"] for (_, _, meta) in collection.rows.values())
    assert "page" not in chunks_of(library_root, "notes/system.md")[0]


def test_unchanged_files_are_not_embedded_again(library_root):
    write(library_root, "notes/a.md", "Alpha notes.")
    indexer.sync()
    before = len(library_root.embedded)

    result = indexer.sync()

    assert result["updated"] == [] and len(library_root.embedded) == before


def test_new_changed_and_removed_files(library_root):
    write(library_root, "notes/a.md", "Alpha notes.")
    write(library_root, "notes/b.md", "Beta notes.")
    indexer.sync()

    write(library_root, "notes/a.md", "Alpha notes, rewritten. With a second sentence.")
    (library_root.data / "notes" / "b.md").unlink()
    write(library_root, "notes/c.md", "Gamma notes.")
    library_root.embedded.clear()

    result = indexer.sync()

    assert sorted(result["updated"]) == ["notes/a.md", "notes/c.md"] and result["removed"] == ["notes/b.md"]
    assert library_root.embedded == [["Alpha notes, rewritten. With a second sentence."], ["Gamma notes."]]
    assert chunks_of(library_root, "notes/b.md") == []
    assert len(chunks_of(library_root, "notes/a.md")) == 1  # the old chunk was replaced, not duplicated


def test_files_without_text_are_reported_and_not_reread(library_root, monkeypatch):
    import rag

    write(library_root, "notes/blank.md", "   \n  ")
    write(library_root, "notes/real.md", "Real notes.")
    indexer.sync()
    library_root.embedded.clear()

    assert indexer.sync()["updated"] == []

    monkeypatch.setattr(rag, "_corpus", {"key": None, "by_id": {}})
    files = {f["path"]: f for f in indexer.documents_status()["files"]}
    assert files["notes/blank.md"]["no_text"] is True and files["notes/blank.md"]["chunks"] == 0
    assert files["notes/real.md"]["chunks"] == 1 and files["notes/real.md"]["no_text"] is False


def test_an_unreadable_file_does_not_stop_the_others(library_root):
    (library_root.data / "notes" / "broken.docx").write_bytes(b"not a zip file")
    write(library_root, "notes/fine.md", "Fine notes.")

    result = indexer.sync()

    assert result["chunks"] == 1
    assert "broken.docx" in next(iter(indexer.status()["failed"]))


def test_index_from_another_embedding_model_is_rebuilt(library_root, monkeypatch):
    write(library_root, "notes/a.md", "Alpha notes.")
    indexer.sync()
    monkeypatch.setattr(settings, "embedding_model", "all-MiniLM-L6-v2")

    result = indexer.sync()

    assert result["updated"] == ["notes/a.md"]
    assert library_root.client.collections[store.COLLECTION_NAME].metadata["embedding_model"] == "all-MiniLM-L6-v2"


def test_chunks_indexed_before_hashes_existed_are_refreshed_once(library_root):
    write(library_root, "notes/a.md", "Alpha notes.")
    indexer.sync()
    collection = library_root.client.collections[store.COLLECTION_NAME]
    for key, (doc, emb, meta) in list(collection.rows.items()):
        collection.rows[key] = (doc, emb, {k: v for k, v in meta.items() if k != "file_hash"})

    assert indexer.sync()["updated"] == ["notes/a.md"]
    assert indexer.sync()["updated"] == []


def test_pptx_slides_become_pages(library_root):
    slide = ('<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
             'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>{}</a:t></a:r></a:p></p:sld>')
    with zipfile.ZipFile(library_root.data / "pdfs" / "deck.pptx", "w") as z:
        z.writestr("ppt/slides/slide1.xml", slide.format("Intro to gradients."))
        z.writestr("ppt/slides/slide2.xml", slide.format("Directional derivatives."))

    indexer.sync()

    assert [m["page"] for m in chunks_of(library_root, "pdfs/deck.pptx")] == [1, 2]


def test_a_change_during_a_sync_triggers_another_sync(library_root, monkeypatch):
    calls, release = [], threading.Event()

    def slow_sync():
        calls.append(time.monotonic())
        if len(calls) == 1:
            release.wait(2)
        return {"chunks": 0, "updated": [], "removed": []}

    monkeypatch.setattr(indexer, "sync", slow_sync)

    assert indexer.start_sync() is True
    assert indexer.start_sync() is False  # queued behind the running one
    assert indexer.status()["running"] is True
    release.set()
    for _ in range(100):
        if not indexer.status()["running"]:
            break
        time.sleep(0.02)

    assert len(calls) == 2 and indexer.status()["running"] is False


def test_keyword_search_sees_an_edited_file_with_the_same_number_of_chunks(library_root, monkeypatch):
    import rag

    monkeypatch.setattr(rag, "_corpus", {"key": None, "by_id": {}})
    write(library_root, "notes/a.md", "Dijkstra finds shortest paths.")
    indexer.sync()
    collection = library_root.client.collections[store.COLLECTION_NAME]
    assert "Dijkstra" in next(iter(rag._get_corpus(collection).values()))[0]

    write(library_root, "notes/a.md", "Kruskal builds a minimum spanning tree.")  # still one chunk
    indexer.sync()

    texts = [text for text, _ in rag._get_corpus(collection).values()]
    assert texts == ["Kruskal builds a minimum spanning tree."]
