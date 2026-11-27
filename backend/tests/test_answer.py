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
    assert rag.tokenize("Explain backpropagation? What's my note's a/b test?") == ["explain", "backpropagation", "test"]
