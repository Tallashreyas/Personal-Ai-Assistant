"""Retrieval and prompts for the assistant's two modes.

- "rag" (My documents): search the user's indexed notes and PDFs and answer from the excerpts.
- "llm" (General): answer from the model's general knowledge.

Both modes send the same system prompt and the recent conversation, so the assistant remembers
what the user told it (their name, what a follow-up question refers to) in either mode.
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PureWindowsPath
from typing import Any, Dict, Iterator, List, Optional, Tuple

import store
from config import settings
from local_llm import chat, chat_stream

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
    """All chunks by id, re-fetched only when the collection is rebuilt or its chunks change."""
    key = (collection.id, collection.count(), store.revision())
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
    with store.index_lock:
        collection = store.get_collection()
        if collection is None or collection.count() == 0:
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


def indexed_files() -> List[Dict[str, Any]]:
    """[{"path", "type", "chunks"}] for every file in the index, sorted by path."""
    with store.index_lock:
        collection = store.get_collection()
        if collection is None or collection.count() == 0:
            return []
        corpus = _get_corpus(collection)
    files: Dict[str, Dict[str, Any]] = {}
    for _text, meta in corpus.values():
        path = str(meta.get("source_path", "?"))
        entry = files.setdefault(path, {"path": path, "type": meta.get("source_type"), "chunks": 0})
        entry["chunks"] += 1
    return sorted(files.values(), key=lambda f: f["path"].lower())


# --- Prompts ------------------------------------------------------------------------------

GUIDELINES = """How to respond:
- Be warm, clear and genuinely helpful, like a good tutor.
- Explain properly. For questions about a concept, a method or a problem, give a complete answer: what it is, how it works and why, with an example. Keep only greetings and simple factual questions short.
- When the user asks you to explain more or in more detail, go deeper than your last answer: add steps, reasons, examples and common mistakes instead of repeating yourself.
- Use Markdown to organise longer answers: short paragraphs, headings, bullet or numbered lists, **bold** for key terms, and code blocks for code.
- Remember what the user tells you in this conversation (their name, plans, preferences) and use it naturally when it is relevant.
- Don't make things up. If you aren't sure about something, say so.
- Some messages include excerpts from the user's own documents together with instructions for that message. Follow them."""

DOCS_MESSAGE = """Excerpts from my documents:

{context}

Use these excerpts to answer my message below.
- Explain what the excerpts say fully and clearly: connect their points, explain the terms in plain words, and walk through any steps, examples or formulas they contain.
- The facts (names, numbers, formulas, claims) must come from the excerpts; don't invent any. If you add background from general knowledge to make it easier to follow, mark it "(general knowledge)".
- If the excerpts only briefly mention it, tell me exactly what they say. If they don't cover it, say that my documents don't cover it.
- If my message is about me or our conversation rather than the documents, answer from our conversation instead.

My message: {query}"""

NO_MATCH_NOTE = (
    "(Note from the assistant app: the user's documents were searched and nothing relevant was found. "
    "If they are asking about their documents, say that their documents don't seem to cover this, then help "
    "from general knowledge if you can and say that you are doing so.)"
)
EMPTY_INDEX_NOTE = (
    "(Note from the assistant app: no documents are indexed yet. If they ask about their documents, tell them "
    "to put PDFs in data/pdfs or notes in data/notes and click Re-index in the sidebar.)"
)

# --- How long the answer should be -----------------------------------------------------------

DETAIL_REQUEST = re.compile(
    r"\b(in (more |much more |great |full |greater )?detail|detailed|elaborate|in[- ]depth|step[- ]by[- ]step"
    r"|thorough(ly)?|comprehensive|deep ?dive|go deeper|expand on|more (detail|depth|information|info)"
    r"|explain (it |that |this |them )?(a bit |a little |much |some )?(more|further|again)|tell me more|long(er)? answer)\b",
    re.IGNORECASE,
)
LENGTH_NOTES = {
    "detailed": (
        "(Answer in detail: explain step by step and say why, not just what; define the key terms; give at "
        "least one example; organise it with headings or lists. Several paragraphs are fine.)"
    ),
    "concise": "(Keep this answer short: the key point in a few sentences.)",
}


def answer_length(query: str, profile: Optional[Dict[str, str]] = None) -> str:
    """"detailed" when the message asks for detail, otherwise the user's choice in Memory."""
    if DETAIL_REQUEST.search(query):
        return "detailed"
    chosen = (profile or {}).get("length")
    return chosen if chosen in ("concise", "balanced", "detailed") else "balanced"


def _with_length(content: str, length: str) -> str:
    note = LENGTH_NOTES.get(length)
    return f"{content}\n\n{note}" if note else content


EMPTY_ANSWER = "The model returned an empty answer."
RAG_OPTIONS = {"temperature": 0.2}  # General mode keeps local_llm's default (0.7)


def system_prompt(profile: Optional[Dict[str, str]] = None, today: Optional[datetime] = None) -> str:
    """The same in both modes, so Ollama can reuse its cache for the start of the prompt."""
    today = today or datetime.now()
    name = settings.assistant_name
    identity = f"You are {name}, the user's personal AI assistant." if name else "You are the user's personal AI assistant."
    lines = [
        f"{identity} You run privately on their own computer, using the {settings.ollama_model} model through Ollama.",
        f"Today is {today:%A}, {today.day} {today:%B %Y}.",
    ]
    profile = profile or {}
    facts = []
    if profile.get("name"):
        facts.append(f"- Their name is {profile['name']}.")
    if profile.get("about"):
        facts.append(f"- {profile['about']}")
    if facts:
        lines += ["", "What you know about the user (they told you this; use it when it is relevant):", *facts]
    lines += ["", GUIDELINES]
    return "\n".join(lines)


# --- Conversation memory ------------------------------------------------------------------

HISTORY_MESSAGE_CHARS = 6000  # longer earlier messages are cut to this
HISTORY_STEP = 6  # messages: the history window moves 3 exchanges at a time (see window())


def normalize_history(history: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Earlier turns, cleaned up: user/assistant only, non-empty, alternating, starting with a user
    message and ending with an assistant reply (a question that never got an answer is dropped)."""
    turns: List[Dict[str, Any]] = []
    for item in history or []:
        role, content = item.get("role"), str(item.get("content") or "").strip()
        if role not in ("user", "assistant") or not content:
            continue
        content = content[:HISTORY_MESSAGE_CHARS]
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n\n" + content
            turns[-1]["used_documents"] = bool(item.get("used_documents"))
        else:
            turns.append({"role": role, "content": content, "used_documents": bool(item.get("used_documents"))})
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    if turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


def window(turns: List[Dict[str, Any]], budget: int) -> List[Dict[str, Any]]:
    """The latest turns that fit in `budget` characters; the oldest are dropped first.

    The window's start moves HISTORY_STEP messages at a time. Ollama reuses its cache for an
    unchanged start of the prompt, so a window that slid by one exchange on every message would
    make the model re-read the whole history every time.
    """
    sizes = [len(t["content"]) for t in turns]
    total, start = sum(sizes), 0
    while start < len(turns) and total > budget:
        total -= sum(sizes[start:start + HISTORY_STEP])
        start += HISTORY_STEP
    return turns[start:]


# --- What to search for -------------------------------------------------------------------

SMALL_TALK = re.compile(
    r"^\W*(hi+|hello+|hey+|hiya|yo|thanks?|thank you( (so|very) much)?|thx|ty|ok(ay)?|cool|great|nice|awesome"
    r"|perfect|got it|bye|goodbye|see you|good (morning|afternoon|evening|night))\W*$",
    re.IGNORECASE,
)
# Questions about the user, the assistant or the conversation: answered from memory, not the documents.
ABOUT_US = re.compile(
    r"\b(my name|who am i|about me|(do|did) you (remember|know) (me|my|who|what)"
    r"|what did i (just )?(say|tell|ask|write)|your name|who are you|what are you)\b",
    re.IGNORECASE,
)
FOLLOW_UP_TERMS = 3  # a question with this few keywords probably refers to the previous one


def _document_thread(turns: List[Dict[str, Any]], limit: int = 2) -> List[str]:
    """The last questions (up to `limit`) whose answers came from the documents, oldest first."""
    questions: List[str] = []
    i = len(turns) - 1
    while i >= 1 and len(questions) < limit:
        reply, question = turns[i], turns[i - 1]
        if reply["role"] != "assistant" or question["role"] != "user" or not reply.get("used_documents"):
            break
        questions.insert(0, question["content"])
        i -= 2
    return questions


def retrieval_query(query: str, turns: List[Dict[str, Any]]) -> Optional[str]:
    """What to search the documents for, or None when the message isn't about them.

    A short follow-up ("explain the second point") rarely names its topic, so right after an
    answer from the documents it is searched together with the questions before it.
    """
    if SMALL_TALK.match(query) or ABOUT_US.search(query):
        return None
    if len(tokenize(query)) <= FOLLOW_UP_TERMS:
        thread = _document_thread(turns)
        if thread:
            return "\n".join([*thread, query])
    return query


# --- Retrieval helpers --------------------------------------------------------------------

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
        where = f"page {meta['page']}" if meta.get("page") else f"part {int(meta.get('chunk_index', 0)) + 1}"
        label = f"[{len(parts) + 1}] {_basename(meta.get('source_path', '?'))}, {where}"
        part = f"{label}\n{row['document']}"
        new_size = size + len(part) + (2 if parts else 0)  # 2 = "\n\n" separator
        if parts and new_size > budget:
            break
        parts.append(part)
        used.append(row)
        size = new_size
    return "\n\n".join(parts), used


# --- Answering ----------------------------------------------------------------------------

@dataclass
class Prepared:
    """Everything needed to ask the model, plus what the UI shows next to the answer."""

    mode: str
    messages: List[Dict[str, str]]
    options: Dict[str, Any] = field(default_factory=dict)
    context: str = ""
    rows: List[Dict[str, Any]] = field(default_factory=list)  # the chunks in `context`
    used_documents: bool = False

    @property
    def sources(self) -> List[Dict[str, Any]]:
        """Metadata of each chunk sent to the model, with the start of its text so the app can show it."""
        return [{**r["metadata"], "excerpt": _excerpt(r["document"])} for r in self.rows]


def _excerpt(text: str, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def prepare(
    query: str,
    top_k: int = 5,
    mode: str = "rag",
    history: Optional[List[Dict[str, Any]]] = None,
    profile: Optional[Dict[str, str]] = None,
) -> Prepared:
    """Build the messages for the model: system prompt, recent conversation, then this message
    (in "rag" mode together with the relevant document excerpts and instructions)."""
    turns = normalize_history(history)
    head = [{"role": "system", "content": system_prompt(profile)}]
    head += [{"role": t["role"], "content": t["content"]} for t in window(turns, settings.chat_history_chars)]
    length = answer_length(query, profile)
    detailed = length == "detailed"
    # The length note goes into this message only (not the history), so it never piles up.
    general_options = {"num_predict": settings.ollama_num_predict_detailed} if detailed else {}

    def ask(content: str) -> List[Dict[str, str]]:
        return head + [{"role": "user", "content": _with_length(content, length)}]

    if mode == "llm":
        return Prepared("llm", ask(query), options=general_options)

    search_for = retrieval_query(query, turns)
    if search_for is None:  # small talk, or a question about the user or the conversation
        return Prepared("rag", ask(query), options=general_options)

    # 2x candidates for reranking, minus chunks that are neither close nor share a query word.
    # A detailed answer gets more of the documents to work with.
    wanted = max(top_k, 6) if detailed else top_k
    rows = [r for r in _search_rows(search_for, wanted * 2) if _is_relevant(r)]
    if not rows:
        note = NO_MATCH_NOTE if store.chunk_count() else EMPTY_INDEX_NOTE
        logger.info("RAG: no relevant chunks; answering from general knowledge")
        return Prepared("rag", ask(f"{query}\n\n{note}"), options=general_options)

    rows = _rerank(_filter_by_source(rows, search_for), search_for)
    budget = settings.rag_context_chars * (2 if detailed else 1)
    context, used = _build_context(rows, budget)
    logger.info("RAG: using %d of %d chunks; context length=%d; %s answer", len(used), len(rows), len(context), length)
    return Prepared(
        "rag",
        ask(DOCS_MESSAGE.format(context=context, query=query)),
        options={**RAG_OPTIONS, **general_options},
        context=context,
        rows=used,
        used_documents=True,
    )


def _empty_answer(prepared: Prepared) -> str:
    if not prepared.rows:
        return EMPTY_ANSWER
    top = prepared.rows[0]
    return (f"{EMPTY_ANSWER}\n\nMost relevant snippet ({_basename(top['metadata'].get('source_path', '?'))}):\n"
            f"{top['document'][:500]}")


def generate(prepared: Prepared) -> str:
    return chat(prepared.messages, options=prepared.options) or _empty_answer(prepared)


def generate_stream(prepared: Prepared) -> Iterator[str]:
    produced = False
    for piece in chat_stream(prepared.messages, options=prepared.options):
        produced = produced or bool(piece.strip())
        yield piece
    if not produced:
        yield _empty_answer(prepared)


def answer_rag_question(
    query: str,
    top_k: int = 5,
    mode: str = "rag",
    history: Optional[List[Dict[str, Any]]] = None,
    profile: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    mode:
    - "rag": answer from documents when relevant chunks exist, else from general knowledge.
    - "llm": bypass retrieval and answer from general model knowledge.

    Returns {answer, context, sources, used_documents}; sources are the chunks in `context`.
    """
    prepared = prepare(query, top_k, mode, history, profile)
    return {
        "answer": generate(prepared),
        "context": prepared.context,
        "sources": prepared.sources,
        "used_documents": prepared.used_documents,
    }
