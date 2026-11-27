import logging
import re
from pathlib import Path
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


def answer_rag_question(query: str, top_k: int = 5, mode: str = "rag") -> Dict[str, Any]:
    """
    mode:
    - "rag": answer from documents when available.
    - "llm": bypass retrieval and answer from general model knowledge.
    """
    is_general_mode = mode == "llm"

    if is_general_mode:
        general_prompt = f"""Answer fully and helpfully in multiple paragraphs, similar in depth to ChatGPT.
Be clear, organized, and cover the key points the question implies.
Question: {query}"""
        try:
            general_answer = answer_with_ollama(general_prompt).strip()
        except Exception as e:
            # Surface LLM errors to the API layer
            raise RuntimeError(f"LLM error: {e}")
        if not general_answer:
            general_answer = "No answer available."
        return {"answer": general_answer, "context": "", "sources": []}

    # Hybrid search: combine semantic + keyword matching
    results = hybrid_search(query, top_k * 2)  # Get 2x more for better reranking
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]

    # If no documents retrieved, fall back to general LLM response
    if not docs:
        general_prompt = f"""Answer fully and helpfully in multiple paragraphs, similar in depth to ChatGPT.
Be clear, organized, and cover the key points the question implies.
Question: {query}"""
        general_answer = answer_with_ollama(general_prompt).strip()
        if not general_answer:
            general_answer = "No answer available."
        return {"answer": general_answer, "context": "", "sources": []}

    # Keep prompt compact for speed
    max_chars = 3200
    joined = "\n---\n".join(docs)
    context = joined[:max_chars]

    stop_words = {"what", "whats", "are", "is", "the", "a", "an", "about", "in", "of", "for", "to",
                  "my", "your", "you", "i", "me", "we", "our", "us",
                  "note", "notes", "please", "provide", "information", "more", "details", "tell", "s"}

    def tokenize(text: str):
        # Normalize fancy apostrophes to plain
        normalized = text.lower().replace("’", "'").replace("‘", "'").replace("`", "'").replace("´", "'")
        return [t for t in re.findall(r"\w+", normalized) if t and t not in stop_words]

    query_terms = tokenize(query)
    context_lower = context.lower()

    # Filter by explicit source hints in query (e.g., "pdf", "note")
    preferred_source = None
    q_lower = query.lower()
    if "pdf" in q_lower or "slides" in q_lower:
        preferred_source = "pdf"
    elif "note" in q_lower or "notes" in q_lower:
        preferred_source = "note"

    def filter_by_source(docs, metas, source):
        if not source:
            return docs, metas
        filtered = [(d, m) for d, m in zip(docs, metas) if m.get("source_type") == source]
        if filtered:
            fd, fm = zip(*filtered)
            return list(fd), list(fm)
        return docs, metas  # fall back if nothing matched

    docs, metas = filter_by_source(docs, metas, preferred_source)

    # Rerank retrieved chunks by keyword matches in content + metadata
    def rerank_by_content_and_metadata(docs, metas, orig_query_lower):
        scored = []
        doc_lower_texts = [d.lower() for d in docs]
        
        for idx, (doc, meta) in enumerate(zip(docs, metas)):
            path = str(meta.get("source_path", "")).lower()
            filename = Path(path).name.lower()
            doc_text = doc_lower_texts[idx]
            score = 0
            
            # Boost score for keyword matches in document text
            for term in query_terms:
                if term:
                    # Exact word match in text (higher boost)
                    if f" {term} " in f" {doc_text} ":
                        score += 3
                    # Substring match in text
                    elif term in doc_text:
                        score += 1
                    # Match in filename/path
                    if term in path or term in filename:
                        score += 2
            
            # Boost for specific source types if mentioned in query (check original query)
            if any(t in {"lecture", "chapter", "slides"} for t in query_terms) and meta.get("source_type") == "pdf":
                score += 2
            if ("note" in orig_query_lower or "notes" in orig_query_lower) and meta.get("source_type") == "note":
                score += 5  # Strong boost for note type when asking about notes
            
            scored.append((score, idx, doc, meta))
        
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [s[2] for s in scored], [s[3] for s in scored]

    docs, metas = rerank_by_content_and_metadata(docs, metas, q_lower)
    joined = "\n---\n".join(docs)
    context = joined[:max_chars]

    # Prompt: force using the provided context and forbid refusals/meta
    prompt = f"""You are answering using the provided context only.

Question: {query}

Context:
{context}

Instructions:
- Use the context to answer; the context IS provided above.
- Do not say you lack access or cannot see the context.
- Write a thorough answer in multiple paragraphs (like ChatGPT), paraphrased (no verbatim copy).
- Be clear, organized, and include the key details from the context.
- Do not mention "context" or "documents" in the answer.

Answer:"""

    # Helper: extract most relevant sentence(s) based on query terms
    def extract_relevant_sentence() -> str:
        stop_words = {"what", "are", "my", "the", "a", "an", "is", "about", "notes", "note", "your", "you", "i", "will", "to", "of", "please", "provide", "information", "more", "details"}
        query_terms = [t for t in query.lower().split() if t not in stop_words]
        sentences = [s.strip() for s in context.split('.') if s.strip()]
        scored = []
        for sent in sentences:
            sent_lower = sent.lower()
            matches = sum(1 for term in query_terms if term in sent_lower)
            scored.append((matches, sent))
        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            best_score, best_sentence = scored[0]
            # If we found matches, or nothing else is available, return best sentence
            joined = best_sentence if best_score > 0 else best_sentence
            return joined[:200] + ("..." if len(joined) > 200 else "")
        return "No context found"

    try:
        print(f"RAG: calling model with {len(docs)} docs; context length={len(context)}")
        answer = answer_with_ollama(prompt)
    except Exception as e:
        # If the model fails, raise to be handled by API layer
        raise RuntimeError(f"LLM error during RAG answer: {e}")

    # If model returned nothing, fall back immediately with extracted sentence
    if not answer.strip():
        answer = extract_relevant_sentence()

    # If the model refuses or claims no access, fall back to manual extraction
    refusal_markers = [
        "unable to access",
        "do not have access",
        "cannot access",
        "no access",
        "cannot see the context",
        "lack access",
        "no context available",
        "unable to provide specific details",
        "without more context",
        "provide more information",
        "cannot provide specific details",
    ]

    if any(marker in answer.lower() for marker in refusal_markers):
        answer = extract_relevant_sentence()
    
    # Check if answer is too similar to context (verbatim copy)
    # Simple check: if answer is nearly identical to context, extract key info manually
    answer_lower = answer.lower().strip()
    context_lower = context.lower().strip()
    query_lower = query.lower()
    
    # Filter out stop words to focus on key terms
    stop_words = {"what", "are", "my", "the", "a", "an", "is", "about", "notes", "note", "your", "you", "i", "will", "please", "provide", "information", "more", "details"}
    query_terms = [term for term in query_lower.split() if term not in stop_words]
    
    # If answer matches context exactly or is very similar, extract relevant parts
    if answer_lower == context_lower or (len(context_lower) > 0 and answer_lower in context_lower):
        # Model copied verbatim - extract sentences that actually answer the query
        sentences = [s.strip() for s in context.split('.') if s.strip()]
        relevant_sentences = []
        
        # Score sentences by how many key query terms they contain
        for sentence in sentences:
            sentence_lower = sentence.lower()
            # Count how many key query terms appear in this sentence
            term_matches = sum(1 for term in query_terms if term in sentence_lower)
            if term_matches > 0:
                relevant_sentences.append((term_matches, sentence))
        
        if relevant_sentences:
            # Sort by relevance (most query terms first)
            relevant_sentences.sort(key=lambda x: x[0], reverse=True)
            # Take the most relevant sentence(s)
            best_sentence = relevant_sentences[0][1]
            # If there's a second highly relevant sentence, include it
            if len(relevant_sentences) > 1 and relevant_sentences[1][0] == relevant_sentences[0][0]:
                answer = f"{best_sentence}. {relevant_sentences[1][1]}"
            else:
                answer = best_sentence
        else:
            # No direct matches - extract sentences that might be related
            # Look for sentences near query terms or containing related words
            answer = context[:150] + "..." if len(context) > 150 else context
    
    # Clean up common introductory phrases
    prefixes_to_remove = [
        "a summary of the relevant information in the context:",
        "based on the context,",
        "according to the context,",
        "the context",
        "the notes",
        "the documents",
        "here's",
        "sure,",
        "the answer is",
    ]
    
    answer_lower = answer.lower()
    for prefix in prefixes_to_remove:
        if answer_lower.startswith(prefix):
            # Remove prefix and clean up
            answer = answer[len(prefix):].lstrip(": ,").strip()
            # Capitalize first letter
            if answer:
                answer = answer[0].upper() + answer[1:] if len(answer) > 1 else answer.upper()
            break
    
    # Post-process: if model says "no information" or answer lacks query terms, extract directly
    if any(phrase in answer.lower() for phrase in ["doesn't provide", "cannot answer", "no information", "not provide"]):
        answer = extract_relevant_sentence()

    # If the final answer still does not contain any key query term, replace with extracted
    if query_terms and not any(term in answer.lower() for term in query_terms):
        answer = extract_relevant_sentence()

    # Final guard: if the answer still claims missing context/details, force extraction
    refusal_phrases_final = [
        "unable to provide",
        "without more context",
        "need more information",
        "cannot provide specific",
    ]
    if any(p in answer.lower() for p in refusal_phrases_final):
        answer = extract_relevant_sentence()
    
    return {
        "answer": answer,
        "context": context,
        "sources": metas
    }
