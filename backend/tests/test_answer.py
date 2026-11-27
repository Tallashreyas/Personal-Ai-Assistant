import pytest

import rag

NOTE = "data/notes/system.txt_chunk_0"
PDF = "data/pdfs/ml.pdf_chunk_0"
DOCS = {
    NOTE: (
        "System design notes. Load balancers spread traffic. Caching stores results. Sharding splits data.",
        {"source_path": "notes/system.txt", "source_type": "note", "chunk_index": 0},
    ),
    PDF: (
        "Backpropagation applies the chain rule to compute gradients of the loss.",
        {"source_path": "pdfs/ml.pdf", "source_type": "pdf", "chunk_index": 0},
    ),
}


@pytest.fixture
def docs(fake_store):
    return fake_store(DOCS, ranking=[(NOTE, 0.3), (PDF, 0.35)])


@pytest.mark.parametrize(
    "query, llm_answer",
    [
        # a. "?" stuck to the query term made the "no query term in answer" rule fire
        ("Explain backpropagation?", "It computes gradients layer by layer, from the output back to the input."),
        # b. an honest "no information" answer was replaced by an unrelated sentence
        ("How do I deploy Kubernetes?", "There is no information about Kubernetes in your notes."),
        # c. the prefix stripper turned "The notes describe" into "Describe"
        ("What do my notes say about system design?", "The notes describe system design: load balancers, caching and sharding."),
        # d. a short answer that also appears in the context was treated as a verbatim copy
        ("What is caching?", "Caching stores results"),
    ],
)
def test_llm_answer_is_returned_unchanged(docs, fake_llm, query, llm_answer):
    fake_llm(llm_answer)

    result = rag.answer_rag_question(query, top_k=4)

    assert result["answer"] == llm_answer


def test_empty_llm_answer_returns_message_and_labelled_snippet(docs, fake_llm):
    fake_llm("")

    result = rag.answer_rag_question("What is caching?", top_k=4)

    assert result["answer"].startswith("The model returned an empty answer.")
    assert "snippet" in result["answer"].lower()
    assert "Caching stores results" in result["answer"]


def test_rag_uses_low_temperature_and_grounded_prompt(docs, fake_llm):
    calls = fake_llm("ok")

    rag.answer_rag_question("Explain backpropagation", top_k=4)

    assert calls[0]["options"]["temperature"] == pytest.approx(0.2)
    prompt = calls[0]["prompt"]
    assert "Backpropagation applies the chain rule" in prompt
    assert "lack access" not in prompt
    assert "Do not mention" not in prompt


def test_llm_mode_keeps_default_temperature(fake_llm):
    calls = fake_llm("general answer")

    result = rag.answer_rag_question("What is Python?", mode="llm")

    assert result["answer"] == "general answer"
    assert not (calls[0]["options"] or {}).get("temperature")  # local_llm default (0.7)


def test_tokenizer_strips_punctuation_stop_words_and_short_terms():
    assert rag.tokenize("Explain backpropagation? What's my note's a/b test?") == ["backpropagation", "test"]


# --- P1-1: context budget; sources are exactly the chunks the model saw ---

def _chunk(i, n_chars=1000, source="pdfs/lecture.pdf"):
    return (f"data/{source}_chunk_{i}",
            (f"chunk{i} gradient " + "x" * n_chars, {"source_path": source, "source_type": "pdf", "chunk_index": i}))


def test_context_is_whole_chunks_within_budget_and_sources_match(fake_store, fake_llm, monkeypatch):
    docs = dict(_chunk(i) for i in range(5))
    fake_store(docs, ranking=[(doc_id, 0.2 + i / 100) for i, doc_id in enumerate(docs)])
    calls = fake_llm("answer")
    monkeypatch.setattr(rag.settings, "rag_context_chars", 2500)

    result = rag.answer_rag_question("gradient", top_k=5)

    assert len(result["context"]) <= 2500
    included = [i for i in range(5) if f"chunk{i} gradient" in result["context"]]
    assert included == [0, 1]  # whole chunks only, in rank order
    assert result["context"].count("x" * 1000) == 2  # not cut mid-chunk
    assert [s["chunk_index"] for s in result["sources"]] == included
    assert "[1] lecture.pdf (chunk 0)" in result["context"]
    assert result["context"] in calls[0]["prompt"]
    assert result["used_documents"] is True


def test_first_chunk_is_included_even_if_over_budget(fake_store, fake_llm, monkeypatch):
    fake_store(dict([_chunk(0, n_chars=3000)]))
    fake_llm("answer")
    monkeypatch.setattr(rag.settings, "rag_context_chars", 500)

    result = rag.answer_rag_question("gradient")

    assert [s["chunk_index"] for s in result["sources"]] == [0]


# --- P1-2: relevance gate and the empty-collection fallback ---

def test_irrelevant_chunks_fall_back_to_general_mode(fake_store, fake_llm):
    fake_store(DOCS, ranking=[(NOTE, 0.89), (PDF, 0.93)])
    calls = fake_llm("Hello! How can I help?")

    result = rag.answer_rag_question("hi")

    assert result == {"answer": "Hello! How can I help?", "context": "", "sources": [], "used_documents": False}
    assert "Load balancers" not in calls[0]["prompt"] and "Backpropagation" not in calls[0]["prompt"]


def test_distant_chunk_with_keyword_hit_is_still_used(fake_store, fake_llm):
    fake_store(DOCS, ranking=[(PDF, 0.85), (NOTE, 0.92)])
    fake_llm("answer")

    result = rag.answer_rag_question("What are my notes about system design?")

    assert result["used_documents"] is True
    assert [s["source_path"] for s in result["sources"]] == ["notes/system.txt"]  # the PDF is dropped


def test_empty_collection_answers_from_general_knowledge(fake_store, fake_llm):
    fake_store({})
    fake_llm("general")

    result = rag.answer_rag_question("What is caching?")

    assert result["used_documents"] is False and result["sources"] == []


# --- P1-3: reranking noise ---

def _row(source_path, text="unrelated text", source_type="pdf"):
    return {"document": text, "metadata": {"source_path": source_path, "source_type": source_type},
            "distance": 0.5, "keyword_hits": 0}


def test_rerank_matches_file_name_not_folders():
    in_folder = _row(r"C:\Users\me\personal-ai-assistant\data\pdfs\calculus.pdf")
    in_name = _row("notes/assistant_setup.txt", source_type="note")

    ranked = rag._rerank([in_folder, in_name], "assistant")

    assert ranked[0] is in_name


def test_source_hints_use_word_boundaries():
    rows = [_row("pdfs/a.pdf"), _row("notes/b.txt", source_type="note")]

    assert rag._filter_by_source(rows, "how do we denote a footnote?") == rows
    assert rag._filter_by_source(rows, "what do my notes say?") == [rows[1]]
    assert rag._filter_by_source(rows, "summarize the slides") == [rows[0]]
