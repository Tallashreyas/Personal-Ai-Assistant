"""
RAG-ready text chunker.

Features:
- Token-based chunking (LLM accurate)
- Sentence-aware splitting
- Token overlap between chunks
- Handles very long sentences safely
- Rich metadata for vector databases
- Deterministic, production-safe

Dependency:
    pip install tiktoken
"""

from dataclasses import dataclass
from typing import List, Dict, Optional
import re
import uuid

import tiktoken


# =========================
# Data structure
# =========================

@dataclass
class Chunk:
    id: str
    text: str
    token_count: int
    chunk_index: int
    start_char: int
    end_char: int
    metadata: Dict


# =========================
# Token utilities
# =========================

def get_tokenizer(model: str = "gpt-4o-mini"):
    """Return tokenizer for a given OpenAI-compatible model."""
    return tiktoken.encoding_for_model(model)


def count_tokens(text: str, tokenizer) -> int:
    """Count tokens in text using provided tokenizer."""
    return len(tokenizer.encode(text))


# =========================
# Sentence splitting
# =========================

def split_into_sentences(text: str) -> List[str]:
    """
    Lightweight sentence splitter.
    Works well for RAG without heavy NLP dependencies.
    """
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return [s.strip() for s in sentences if s.strip()]


# =========================
# Internal helpers
# =========================

def _get_overlap_text(text: str, tokenizer, overlap_tokens: int) -> str:
    """Extract last N tokens from text and decode them."""
    token_ids = tokenizer.encode(text)
    overlap_tokens = min(overlap_tokens, len(token_ids))
    return tokenizer.decode(token_ids[-overlap_tokens:])


def _build_chunk(
    text: str,
    tokenizer,
    source: str,
    chunk_index: int,
    start_char: int,
    end_char: int,
    extra_metadata: Optional[dict],
) -> Chunk:
    """Create a Chunk object with metadata."""
    return Chunk(
        id=str(uuid.uuid4()),
        text=text.strip(),
        token_count=count_tokens(text, tokenizer),
        chunk_index=chunk_index,
        start_char=start_char,
        end_char=end_char,
        metadata={
            "source": source,
            **(extra_metadata or {}),
        },
    )


# =========================
# Main RAG chunker
# =========================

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
        max_tokens: Maximum tokens per chunk
        overlap_tokens: Token overlap between consecutive chunks
        model: Model name for tokenizer
        extra_metadata: Additional metadata to attach to each chunk

    Returns:
        List of Chunk objects
    """
    if not text.strip():
        return []

    if overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be smaller than max_tokens")

    tokenizer = get_tokenizer(model)
    sentences = split_into_sentences(text)

    chunks: List[Chunk] = []
    current_sentences: List[str] = []
    current_tokens = 0

    chunk_index = 0
    char_cursor = 0

    for sentence in sentences:
        sentence_tokens = count_tokens(sentence, tokenizer)

        # Case 1: sentence alone exceeds max_tokens → force split
        if sentence_tokens > max_tokens:
            words = sentence.split()
            buffer = ""

            for word in words:
                candidate = buffer + (" " if buffer else "") + word
                if count_tokens(candidate, tokenizer) > max_tokens:
                    chunks.append(
                        _build_chunk(
                            buffer,
                            tokenizer,
                            source,
                            chunk_index,
                            char_cursor,
                            char_cursor + len(buffer),
                            extra_metadata,
                        )
                    )
                    chunk_index += 1
                    buffer = word
                else:
                    buffer = candidate

            if buffer:
                chunks.append(
                    _build_chunk(
                        buffer,
                        tokenizer,
                        source,
                        chunk_index,
                        char_cursor,
                        char_cursor + len(buffer),
                        extra_metadata,
                    )
                )
                chunk_index += 1

            current_sentences = []
            current_tokens = 0
            continue

        # Case 2: sentence fits current chunk
        if current_tokens + sentence_tokens <= max_tokens:
            current_sentences.append(sentence)
            current_tokens += sentence_tokens
        else:
            # Flush current chunk
            chunk_text = " ".join(current_sentences)
            chunks.append(
                _build_chunk(
                    chunk_text,
                    tokenizer,
                    source,
                    chunk_index,
                    char_cursor,
                    char_cursor + len(chunk_text),
                    extra_metadata,
                )
            )
            chunk_index += 1

            # Apply token overlap
            overlap_text = _get_overlap_text(
                chunk_text, tokenizer, overlap_tokens
            )

            current_sentences = [overlap_text, sentence]
            current_tokens = (
                count_tokens(overlap_text, tokenizer) + sentence_tokens
            )

        char_cursor += len(sentence) + 1

    # Flush remaining text
    if current_sentences:
        chunk_text = " ".join(current_sentences)
        chunks.append(
            _build_chunk(
                chunk_text,
                tokenizer,
                source,
                chunk_index,
                char_cursor,
                char_cursor + len(chunk_text),
                extra_metadata,
            )
        )

    return chunks
