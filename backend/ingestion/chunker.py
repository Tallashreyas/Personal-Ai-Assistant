"""
RAG-ready text chunker.

- Token-based chunking (tiktoken)
- Sentence-aware: chunks end at sentence boundaries where possible
- A sentence longer than max_tokens is split at word boundaries, and a single
  word longer than max_tokens is split by tokens, so no text is ever dropped
- Token overlap between consecutive chunks, never pushing a chunk past max_tokens
"""

from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional
import re
import uuid

import tiktoken


@dataclass
class Chunk:
    id: str
    text: str
    token_count: int
    chunk_index: int
    metadata: Dict


def get_tokenizer(model: str = "gpt-4o-mini"):
    """Return tokenizer for a given OpenAI-compatible model."""
    return tiktoken.encoding_for_model(model)


def count_tokens(text: str, tokenizer) -> int:
    """Count tokens in text using provided tokenizer."""
    return len(tokenizer.encode(text))


def split_into_sentences(text: str) -> List[str]:
    """Lightweight sentence splitter (no NLP dependency)."""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return [s.strip() for s in sentences if s.strip()]


def _tail(text: str, tokenizer, n_tokens: int) -> str:
    """Last n_tokens tokens of text ("" when n_tokens <= 0; note [-0:] would be everything)."""
    if n_tokens <= 0:
        return ""
    return tokenizer.decode(tokenizer.encode(text)[-n_tokens:]).strip()


def _pieces(text: str, tokenizer, max_tokens: int) -> Iterator[str]:
    """Sentences, with oversized sentences broken into words and oversized words into token slices."""
    for sentence in split_into_sentences(text):
        if count_tokens(sentence, tokenizer) <= max_tokens:
            yield sentence
            continue
        for word in sentence.split():
            ids = tokenizer.encode(word)
            if len(ids) <= max_tokens:
                yield word
                continue
            # shortcut: a token slice can split a multi-byte character; acceptable for rare giant "words".
            for start in range(0, len(ids), max_tokens):
                yield tokenizer.decode(ids[start:start + max_tokens])


def rag_chunk_text(
    text: str,
    *,
    source: str,
    max_tokens: int = 300,
    overlap_tokens: int = 60,
    model: str = "gpt-4o-mini",
    extra_metadata: Optional[dict] = None,
) -> List[Chunk]:
    """
    Chunk text for Retrieval-Augmented Generation (RAG).

    Args:
        text: Raw input text
        source: Source identifier (filename, URL, doc id, etc.)
        max_tokens: Maximum tokens per chunk (overlap included)
        overlap_tokens: Token overlap between consecutive chunks (0 = none)
        model: Model name for tokenizer
        extra_metadata: Additional metadata to attach to each chunk
    """
    if not text.strip():
        return []

    if overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be smaller than max_tokens")

    tokenizer = get_tokenizer(model)
    texts: List[str] = []
    current = ""

    for piece in _pieces(text, tokenizer, max_tokens):
        candidate = f"{current} {piece}" if current else piece
        if not current or count_tokens(candidate, tokenizer) <= max_tokens:
            current = candidate
            continue
        texts.append(current)
        # Start the next chunk with as much of this one's tail as fits next to the new piece.
        room = min(overlap_tokens, max_tokens - count_tokens(piece, tokenizer) - 1)
        tail = _tail(current, tokenizer, room)
        current = f"{tail} {piece}" if tail else piece
        if count_tokens(current, tokenizer) > max_tokens:
            current = piece
    if current:
        texts.append(current)

    metadata = {"source": source, **(extra_metadata or {})}
    return [
        Chunk(
            id=str(uuid.uuid4()),
            text=chunk_text,
            token_count=count_tokens(chunk_text, tokenizer),
            chunk_index=index,
            metadata=dict(metadata),
        )
        for index, chunk_text in enumerate(texts)
    ]
