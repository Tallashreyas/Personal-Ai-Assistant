import rag

DOCS = {
    "data/notes/a.txt_chunk_0": ("System design: load balancers, caching and sharding.", {"source_path": "notes/a.txt", "source_type": "note", "chunk_index": 0}),
    "data/pdfs/b.pdf_chunk_0": ("The chain rule for functions of two variables.", {"source_path": "pdfs/b.pdf", "source_type": "pdf", "chunk_index": 0}),
    "data/pdfs/b.pdf_chunk_1": ("Partial derivatives (design of gradients).", {"source_path": "pdfs/b.pdf", "source_type": "pdf", "chunk_index": 1}),
    "data/pdfs/b.pdf_chunk_2": ("Unrelated text about integrals.", {"source_path": "pdfs/b.pdf", "source_type": "pdf", "chunk_index": 2}),
}


def test_hybrid_search_handles_nested_chroma_results(fake_store):
    # Regression for P0-1: zipping the outer ids list raised "unhashable type: 'list'".
    fake_store(DOCS, ranking=[("data/pdfs/b.pdf_chunk_0", 0.4), ("data/notes/a.txt_chunk_0", 0.5)])

    result = rag.hybrid_search("system design", top_k=2)

    ids = result["ids"][0]
    # The note has two exact keyword hits, so it outranks the better semantic match.
    assert ids == ["data/notes/a.txt_chunk_0", "data/pdfs/b.pdf_chunk_0"]
    assert result["documents"][0][0] == DOCS[ids[0]][0]
    assert result["metadatas"][0][0] == DOCS[ids[0]][1]
    assert result["distances"][0] == [0.5, 0.4]


def test_keyword_only_hits_are_added_with_dict_lookup(fake_store):
    # "design)" is touched by punctuation: the old " term " check missed it.
    fake_store(DOCS, ranking=[("data/pdfs/b.pdf_chunk_2", 0.9)])

    result = rag.hybrid_search("design", top_k=3)

    ids = result["ids"][0]
    assert set(ids) == {"data/pdfs/b.pdf_chunk_2", "data/notes/a.txt_chunk_0", "data/pdfs/b.pdf_chunk_1"}
    # Keyword-only results have no semantic distance.
    assert result["distances"][0][ids.index("data/pdfs/b.pdf_chunk_1")] is None
    assert result["keyword_hits"][0][ids.index("data/pdfs/b.pdf_chunk_1")] == 1


def test_one_character_terms_are_ignored(fake_store):
    fake_store(DOCS, ranking=[("data/pdfs/b.pdf_chunk_2", 0.9)])

    result = rag.hybrid_search("a b", top_k=4)

    # Only the semantic hit; "a"/"b" would otherwise substring-match every chunk.
    assert result["ids"][0] == ["data/pdfs/b.pdf_chunk_2"]


def test_empty_collection_returns_empty_result(fake_store):
    collection = fake_store({})

    result = rag.hybrid_search("anything", top_k=5)

    assert result["ids"] == [[]] and result["documents"] == [[]]
    assert collection.last_n_results is None  # never queried


def test_n_results_is_clamped_to_collection_size(fake_store):
    collection = fake_store(DOCS)

    rag.hybrid_search("integrals", top_k=50)

    assert collection.last_n_results == len(DOCS)


def test_corpus_is_cached_until_count_changes(fake_store):
    collection = fake_store(dict(DOCS))

    rag.hybrid_search("design", top_k=2)
    rag.hybrid_search("chain rule", top_k=2)
    assert collection.get_calls == 1

    collection.docs["data/notes/c.txt_chunk_0"] = ("Kubernetes design notes.", {"source_path": "notes/c.txt", "source_type": "note", "chunk_index": 0})
    result = rag.hybrid_search("kubernetes", top_k=5)
    assert collection.get_calls == 2
    assert "data/notes/c.txt_chunk_0" in result["ids"][0]
