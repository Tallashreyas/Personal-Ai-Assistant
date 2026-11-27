import logging
import re
from pathlib import PureWindowsPath
from typing import Any, Dict, List, Tuple

import store
from config import settings
from local_llm import answer_with_ollama

logger = logging.getLogger(__name__)

# One stop-word list for retrieval, reranking and the relevance gate. Question words and
# greetings are included so that e.g. "how" or "hi" never count as a keyword hit.
STOP_WORDS = frozenset("""
a about all also an and any are as at be been but by can could describe details did do does
explain for from give had has have hello hey hi how i if in information into is it its me more
my no not note notes of on or our please provide say says should show so some tell than thanks
that the their them then there these they this those to us was we were what whats when where
which who why will with would you your
""".split())


def tokenize(text: str) -> List[str]:
    r"""Unique lowercase \w+ terms, minus stop words and 1-character terms.

    Apostrophes (straight or curly) are not \w, so "Newton's" -> "newton" + "s" and the "s" is dropped.
    """
    terms = re.findall(r"\w+", text.lower())
    return list(dict.fromkeys(t for t in terms if len(t) > 1 and t not in STOP_WORDS))


def _keyword_match(terms: List[str], text: str) -> Tuple[int, int]:
    """(terms found as whole words, terms found only inside longer words)."""
    text = text.lower()
    whole = sum(1 for t in terms if re.search(rf"\b{re.escape(t)}\b", text))
    return whole, sum(1 for t in terms if t in text) - whole


_corpus: Dict[str, Any] = {"key": None, "by_id": {}}


def _get_corpus(collection) -> Dict[str, Tuple[str, Dict[str, Any]]]:
    """All chunks by id, re-fetched only when the collection is rebuilt or its size changes."""
    key = (collection.id, collection.count())
    if _corpus["key"] != key:
        data = collection.get(include=["documents", "metadatas"])
        _corpus["by_id"] = dict(zip(data["ids"], zip(data["documents"], data["metadatas"])))
        _corpus["key"] = key
    return _corpus["by_id"]


def _first(result: Dict[str, Any], key: str) -> list:
    return (result.get(key) or [[]])[0] or []


def _search_rows(query: str, top_k: int) -> List[Dict[str, Any]]:
    """Semantic search merged with keyword scoring over the whole corpus, best first.

    Score: semantic rank r (0-based) adds (top_k - r) * 10; each query term adds 10 if it
    appears as a whole word, 3 if only inside a longer word. Keyword-only rows have distance None.
    """
    collection = store.get_collection()
    if collection.count() == 0:
        return []

    semantic = store.query_documents(query, top_k)
    ids, docs = _first(semantic, "ids"), _first(semantic, "documents")
    metas, dists = _first(semantic, "metadatas"), _first(semantic, "distances")
    terms = tokenize(query)

    rows: Dict[str, Dict[str, Any]] = {}
    for rank, doc_id in enumerate(ids):
        whole, partial = _keyword_match(terms, docs[rank])
        rows[doc_id] = {
            "id": doc_id, "document": docs[rank], "metadata": metas[rank],
            "distance": dists[rank] if rank < len(dists) else None,
            "keyword_hits": whole, "score": (top_k - rank) * 10 + 10 * whole + 3 * partial,
        }
    for doc_id, (text, meta) in _get_corpus(collection).items():
        if doc_id in rows:
            continue
        whole, partial = _keyword_match(terms, text)
        if whole or partial:
            rows[doc_id] = {
                "id": doc_id, "document": text, "metadata": meta, "distance": None,
                "keyword_hits": whole, "score": 10 * whole + 3 * partial,
            }
    return sorted(rows.values(), key=lambda r: r["score"], reverse=True)[:top_k]


def hybrid_search(query: str, top_k: int) -> Dict[str, Any]:
    """Chroma-style view of _search_rows (nested lists, one per query) for /debug/retrieve."""
    rows = _search_rows(query, top_k)
    return {
        "ids": [[r["id"] for r in rows]],
        "documents": [[r["document"] for r in rows]],
        "metadatas": [[r["metadata"] for r in rows]],
        "distances": [[r["distance"] for r in rows]],
        "keyword_hits": [[r["keyword_hits"] for r in rows]],
    }


GENERAL_PROMPT = """Answer fully and helpfully in multiple paragraphs.
Be clear, organized, and cover the key points the question implies.
Question: {query}"""

RAG_PROMPT = """You answer questions about the user's own notes and documents.

Rules:
- Answer only from the excerpts below.
- If the excerpts mention the topic only briefly, report exactly what they say about it.
- If they contain nothing relevant, say plainly that your notes don't cover it.
- Do not invent facts, names, numbers or formulas that are not in the excerpts.
- Write a clear, well-organized answer in your own words.

Excerpts:
{context}

Question: {query}

Answer:"""

EMPTY_ANSWER = "The model returned an empty answer."
RAG_OPTIONS = {"temperature": 0.2}  # LLM-only mode keeps local_llm's default (0.7)


def _general_answer(query: str) -> Dict[str, Any]:
    answer = answer_with_ollama(GENERAL_PROMPT.format(query=query))
    return {"answer": answer or EMPTY_ANSWER, "context": "", "sources": [], "used_documents": False}


PDF_HINT = re.compile(r"\b(pdf|slides)\b")
NOTE_HINT = re.compile(r"\bnotes?\b")


def _basename(source_path: Any) -> str:
    # PureWindowsPath splits on "/" and "\", so old absolute Windows paths work as well.
    return PureWindowsPath(str(source_path)).name


def _is_relevant(row: Dict[str, Any]) -> bool:
    """Close enough semantically, or shares a whole word with the query."""
    distance = row["distance"]
    return row["keyword_hits"] > 0 or (distance is not None and distance <= settings.rag_max_distance)


def _filter_by_source(rows: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Keep only PDF or note chunks when the query asks for one (falls back to all rows)."""
    q_lower = query.lower()
    source = "pdf" if PDF_HINT.search(q_lower) else "note" if NOTE_HINT.search(q_lower) else None
    filtered = [r for r in rows if source and r["metadata"].get("source_type") == source]
    return filtered or rows


def _rerank(rows: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Stable sort by keyword matches in the chunk text, file name and source-type hints."""
    terms = tokenize(query)
    wants_note = bool(NOTE_HINT.search(query.lower()))

    def score(row: Dict[str, Any]) -> int:
        meta = row["metadata"]
        # File name only: folder names (data, users, personal-ai-assistant) would match every chunk.
        filename = _basename(meta.get("source_path", "")).lower()
        whole, partial = _keyword_match(terms, row["document"])
        total = 3 * whole + partial + sum(2 for t in terms if t in filename)
        if meta.get("source_type") == "pdf" and any(t in {"lecture", "chapter", "slides"} for t in terms):
            total += 2
        if meta.get("source_type") == "note" and wants_note:
            total += 5
        return total

    return sorted(rows, key=score, reverse=True)


def _build_context(rows: List[Dict[str, Any]], budget: int) -> Tuple[str, List[Dict[str, Any]]]:
    """Whole chunks, labelled with their file, in rank order until `budget` characters are used.

    The first chunk is always included. Returns (context, rows actually included).
    """
    parts: List[str] = []
    used: List[Dict[str, Any]] = []
    size = 0
    for row in rows:
        meta = row["metadata"]
        label = f"[{len(parts) + 1}] {_basename(meta.get('source_path', '?'))} (chunk {meta.get('chunk_index')})"
        part = f"{label}\n{row['document']}"
        new_size = size + len(part) + (2 if parts else 0)  # 2 = "\n\n" separator
        if parts and new_size > budget:
            break
        parts.append(part)
        used.append(row)
        size = new_size
    return "\n\n".join(parts), used


def answer_rag_question(query: str, top_k: int = 5, mode: str = "rag") -> Dict[str, Any]:
    """
    mode:
    - "rag": answer from documents when relevant chunks exist, else from general knowledge.
    - "llm": bypass retrieval and answer from general model knowledge.

    Returns {answer, context, sources, used_documents}; sources are the chunks in `context`.
    """
    if mode == "llm":
        return _general_answer(query)

    # 2x candidates for reranking, minus chunks that are neither close nor share a query word.
    rows = [r for r in _search_rows(query, top_k * 2) if _is_relevant(r)]
    if not rows:
        logger.info("RAG: no relevant chunks (empty collection or nothing within RAG_MAX_DISTANCE); "
                    "answering from general knowledge")
        return _general_answer(query)

    rows = _rerank(_filter_by_source(rows, query), query)
    context, used = _build_context(rows, settings.rag_context_chars)

    logger.info("RAG: calling model with %d of %d chunks; context length=%d", len(used), len(rows), len(context))
    answer = answer_with_ollama(RAG_PROMPT.format(context=context, query=query), options=RAG_OPTIONS)
    if not answer:
        top = used[0]
        answer = (f"{EMPTY_ANSWER}\n\nMost relevant snippet ({_basename(top['metadata'].get('source_path', '?'))}):\n"
                  f"{top['document'][:500]}")

    return {"answer": answer, "context": context, "sources": [r["metadata"] for r in used], "used_documents": True}
