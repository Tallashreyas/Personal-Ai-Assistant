import pytest

from ingestion.chunker import count_tokens, get_tokenizer, rag_chunk_text

TOKENIZER = get_tokenizer()
LONG_SENTENCE = " ".join(f"word{i}" for i in range(25)) + "."
TEXT = f"Alpha one two. Beta three four. {LONG_SENTENCE} Gamma five six."
MIXED = " ".join(
    f"Sentence {i} has {'many ' * (i % 7)}words in it." if i % 5 else "x" * 40 + "."
    for i in range(40)
)


def words_of(chunks):
    return " ".join(c.text for c in chunks).split()


def is_subsequence(needle, haystack):
    it = iter(haystack)
    return all(word in it for word in needle)


def test_text_before_a_long_sentence_is_kept():
    chunks = rag_chunk_text(TEXT, source="t", max_tokens=10, overlap_tokens=0)

    assert words_of(chunks) == TEXT.split()


@pytest.mark.parametrize("text", [TEXT, MIXED])
@pytest.mark.parametrize("max_tokens, overlap", [(10, 0), (10, 3), (12, 8), (30, 10), (300, 60)])
def test_chunk_invariants(text, max_tokens, overlap):
    chunks = rag_chunk_text(text, source="t", max_tokens=max_tokens, overlap_tokens=overlap)

    assert chunks
    assert all(c.text.strip() for c in chunks), "empty chunk"
    assert all(count_tokens(c.text, TOKENIZER) <= max_tokens for c in chunks), "chunk over max_tokens"
    assert all(c.token_count == count_tokens(c.text, TOKENIZER) for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert is_subsequence(text.split(), words_of(chunks)), "text lost or reordered"
    if overlap == 0:
        assert words_of(chunks) == text.split(), "overlap 0 must not repeat text"


def test_overlap_repeats_the_end_of_the_previous_chunk():
    chunks = rag_chunk_text(MIXED, source="t", max_tokens=30, overlap_tokens=5)

    assert len(chunks) > 2
    for prev, nxt in zip(chunks, chunks[1:]):
        assert nxt.text.split()[0] in prev.text  # starts with (part of) the previous tail


def test_single_word_longer_than_max_tokens_is_split_not_emptied():
    word = "supercalifragilisticexpialidocious" * 3

    chunks = rag_chunk_text(f"{word} end.", source="t", max_tokens=5, overlap_tokens=0)

    assert all(c.text and count_tokens(c.text, TOKENIZER) <= 5 for c in chunks)
    assert "".join(c.text for c in chunks).replace(" ", "") == word + "end."


def test_overlap_must_be_smaller_than_max_tokens():
    with pytest.raises(ValueError):
        rag_chunk_text("Some text.", source="t", max_tokens=10, overlap_tokens=10)
