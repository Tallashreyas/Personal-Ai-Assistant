import logging
import re
from typing import Any, Dict, List, Tuple

import store
from local_llm import answer_with_ollama

logger = logging.getLogger(__name__)

# One stop-word list for retrieval and reranking.
STOP_WORDS = frozenset({
    "a", "about", "an", "are", "details", "for", "i", "in", "information", "is", "me", "more",
    "my", "note", "notes", "of", "our", "please", "provide", "tell", "the", "to", "us", "we",
    "what", "whats", "will", "you", "your",
})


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
- If the excerpts do not contain the answer, say plainly that your notes don't cover it.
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
    return {"answer": answer or EMPTY_ANSWER, "context": "", "sources": []}


def _filter_by_source(rows: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Keep only PDF or note chunks when the query asks for one (falls back to all rows)."""
    q_lower = query.lower()
    source = None
    if "pdf" in q_lower or "slides" in q_lower:
        source = "pdf"
    elif "note" in q_lower or "notes" in q_lower:
        source = "note"
    filtered = [r for r in rows if source and r["metadata"].get("source_type") == source]
    return filtered or rows


def _rerank(rows: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Stable sort by keyword matches in the chunk text, file path and source-type hints."""
    terms = tokenize(query)
    q_lower = query.lower()

    def score(row: Dict[str, Any]) -> int:
        path = str(row["metadata"].get("source_path", "")).lower()
        whole, partial = _keyword_match(terms, row["document"])
        total = 3 * whole + partial + sum(2 for t in terms if t in path)
        source_type = row["metadata"].get("source_type")
        if source_type == "pdf" and any(t in {"lecture", "chapter", "slides"} for t in terms):
            total += 2
        if source_type == "note" and "note" in q_lower:
            total += 5
        return total

    return sorted(rows, key=score, reverse=True)


def answer_rag_question(query: str, top_k: int = 5, mode: str = "rag") -> Dict[str, Any]:
    """
    mode:
    - "rag": answer from documents when available.
    - "llm": bypass retrieval and answer from general model knowledge.
    """
    if mode == "llm":
        return _general_answer(query)

    rows = _search_rows(query, top_k * 2)  # 2x candidates for reranking
    if not rows:
        return _general_answer(query)

    rows = _rerank(_filter_by_source(rows, query), query)
    context = "\n---\n".join(r["document"] for r in rows)[:3200]

    logger.info("RAG: calling model with %d chunks; context length=%d", len(rows), len(context))
    answer = answer_with_ollama(RAG_PROMPT.format(context=context, query=query), options=RAG_OPTIONS)
    if not answer:
        snippet = rows[0]["document"][:500]
        answer = f"{EMPTY_ANSWER}\n\nMost relevant snippet from your documents:\n{snippet}"

    return {"answer": answer, "context": context, "sources": [r["metadata"] for r in rows]}
