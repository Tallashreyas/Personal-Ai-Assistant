# Personal AI Assistant

A private AI assistant that runs entirely on your computer, with two modes: **My documents** answers questions from your own lecture PDFs, slides and notes (and shows the pages each answer came from), and **General** answers anything from the model's general knowledge. It remembers the conversation, knows your name, and streams its answers as they are written. Add files by dropping them on the window. Built with React, FastAPI, ChromaDB and Ollama.

---

## Features

| Feature | Description |
|--------|-------------|
| **Two modes** | **My documents** (retrieval-augmented: answers only from your indexed files) and **General** (the model's own knowledge). The app takes on the mode's colour (blue for documents, amber for general) and each answer is marked with where it came from |
| **Conversation memory** | Every message is sent with the recent conversation, so follow-ups and things you said earlier ("my name is …") are remembered, in both modes |
| **Long-term memory** | Your name and a few lines about you (Memory panel) are part of every chat; "my name is …" is saved there automatically, with Undo |
| **Answer length** | Concise, Balanced or Detailed (Memory panel). Asking "explain in detail", "elaborate" or "step by step" in a message always gets a longer, structured answer with more of your documents behind it |
| **Fast first answer** | The model is loaded into memory when the backend starts and when the app opens, and kept loaded (`OLLAMA_KEEP_ALIVE`), so you don't wait for it on the first question |
| **Streaming answers** | Text appears as the model writes it; Stop (or Esc) ends an answer early; Regenerate asks again |
| **Chat history** | Chats are saved in your browser, grouped by day in the sidebar and searchable; any chat can be downloaded as Markdown |
| **Your library in the app** | Add PDFs, PowerPoint (`.pptx`), Word (`.docx`), text and Markdown files with **Add files**, the paperclip, or by dropping them on the window; remove them from the sidebar (they are moved to `data/removed`, not deleted) |
| **Incremental indexing** | Only new or changed files are read and embedded (each chunk stores its file's hash); the backend brings the index up to date when it starts and after every change |
| **Hybrid search** | Semantic (embedding) search plus keyword scoring: each query term found as a whole word in a chunk adds 10, found only inside a longer word adds 3 (not BM25) |
| **Follow-up questions** | A short follow-up right after an answer from your documents ("explain the second point") is searched together with the question before it |
| **Relevance gate** | Chunks are used only if they are within `RAG_MAX_DISTANCE` (cosine) or share a word with the question; otherwise the assistant says your documents don't cover it |
| **Page citations** | Each answer lists the files it used with the PDF page or slide number; click a file to read the passages that were sent to the model |
| **Code highlighting** | Code in answers is highlighted (Python, JavaScript/TypeScript, C-family, Java, SQL, shell, JSON) and has a Copy button |
| **Local-first** | Embeddings and generation run on your machine; no cloud API, no web fonts |
| **Light and dark theme** | Follows your system setting; switch in the top bar |

---

## Architecture

```mermaid
flowchart LR
    subgraph Frontend
        UI[React chat UI]
    end

    subgraph Backend
        API[FastAPI]
        RAG[rag.py: retrieval, memory, prompts]
        LLM[Ollama /api/chat]
        EMB[Sentence Transformers]
        STORE[ChromaDB]
        IDX[indexer.py]
    end

    subgraph Documents
        FILES[data/pdfs + data/notes]
    end

    UI -->|POST /chat/stream: message, history, profile| API
    UI -->|GET /status, POST /warmup| API
    UI -->|POST /documents, DELETE /documents, POST /documents/reindex| API
    API --> RAG
    RAG --> STORE
    RAG --> EMB
    RAG --> LLM
    IDX --> FILES
    IDX --> STORE
```

**What happens when you send a message:**

1. The frontend sends the message, the mode, the conversation so far and your Memory (name, about you).
2. The backend builds the prompt: the same system prompt in both modes (who the assistant is, today's date, what it knows about you), then the most recent part of the conversation that fits in `CHAT_HISTORY_CHARS`.
3. **My documents** mode: hybrid search over ChromaDB. Chunks that are neither within `RAG_MAX_DISTANCE` nor share a word with the question are dropped; the rest are reranked and added, whole and labelled with their file and page, until `RAG_CONTEXT_CHARS`. They go into the message with instructions to answer only from them (temperature 0.2). Small talk and questions about you or the conversation ("what's my name?") skip the search.
4. **General** mode: the message goes to the model as is (temperature 0.7).
5. The answer streams back as newline-delimited JSON: first which sources were used, then the text as it is written.

---

## Tech Stack

| Layer | Technologies |
|-------|----------------|
| **Frontend** | React 19, Vite 7, custom CSS (no UI library or web fonts), a small built-in Markdown renderer and code highlighter |
| **Backend** | FastAPI, Uvicorn, Pydantic |
| **Vector DB** | ChromaDB 1.x (persistent local store) |
| **Embeddings** | `sentence-transformers` — `all-mpnet-base-v2` (768-dim) |
| **LLM** | [Ollama](https://ollama.com/) chat API — default model `gemma:2b` |
| **Document parsing** | `pypdf` (PDF, page by page); PowerPoint and Word files are read directly from their XML (no extra packages); text / Markdown readers |
| **Chunking** | `tiktoken` (token-based, sentence-aware) |
| **Config** | Environment variables, optionally from a `.env` file (`python-dotenv`) |

---

## Project Structure

```
personal-ai-assistant/
├── README.md                 # This file
├── .env.example              # All settings with defaults (copy to .env)
├── backend/
│   ├── main.py               # FastAPI app: /chat, /chat/stream, /status, /warmup, /documents, /health
│   ├── rag.py                # Retrieval, conversation memory, system prompt, answers
│   ├── local_llm.py          # Ollama chat client (streaming), warm-up, model status
│   ├── indexer.py            # Keeps the index in step with data/ (only new or changed files)
│   ├── library.py            # Adding uploaded files to data/ and removing them
│   ├── embeddings.py         # Sentence-transformer model (loaded at startup)
│   ├── store.py              # ChromaDB client and collection accessor
│   ├── config.py             # Settings from environment variables / .env
│   ├── build_vector_store.py # Full rebuild: embed chunks and load them into ChromaDB
│   ├── reindex.py            # Ingestion + full rebuild from the command line (backend stopped)
│   ├── requirements.txt      # Pinned Python dependencies
│   ├── requirements-dev.txt  # + pytest
│   ├── ingestion/
│   │   ├── run_ingestion.py  # Scan data/, parse, chunk → index_raw.json
│   │   ├── parsers.py        # PDF (per page), PowerPoint (per slide, with notes), Word, text
│   │   └── chunker.py        # Token chunker with overlap
│   ├── tests/                # pytest suite (no Chroma, model or Ollama needed)
│   └── scripts/              # Manual debugging scripts (see below)
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # App state: chats, modes, memory, status, streaming, uploads
│   │   ├── components/       # Sidebar, messages, composer, memory dialog, the orb
│   │   ├── api.js            # Backend calls (streaming answers, uploads)
│   │   ├── Markdown.jsx      # Safe Markdown rendering of answers
│   │   ├── highlight.js      # Syntax highlighting for code in answers
│   │   ├── chat.js, memory.js
│   │   ├── index.css         # Colours, fonts, light/dark theme
│   │   └── App.css           # Layout and components
│   ├── .env.example          # VITE_API_URL, VITE_API_TIMEOUT_MS
│   └── package.json
├── data/                     # Your documents (gitignored except the empty folders)
│   ├── pdfs/                 # PDFs and PowerPoint files (.pdf, .pptx)
│   ├── notes/                # Notes and Word files (.txt, .md, .docx)
│   ├── removed/              # Files removed in the app end up here
│   └── index_raw.json        # Generated by reindex.py
└── chroma_store/             # Persistent ChromaDB data (gitignored)
```

---

## Prerequisites

1. **Python 3.10+** (tested with 3.13) — for the backend and ingestion pipeline
2. **Node.js 18+** — for the frontend dev server
3. **[Ollama](https://ollama.com/)** — for local LLM inference

Pull the model the backend will use (default `gemma:2b`):

```powershell
ollama pull gemma:2b
```

To use another model you have pulled (e.g. `qwen2.5:3b` or `llama3.2:3b`, which follow instructions better), set `OLLAMA_MODEL` in `.env` (see [Configuration](#configuration)).

---

## Installation

### 1. Clone the repository

```powershell
git clone <your-repo-url>
cd personal-ai-assistant
```

### 2. Backend setup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` installs the app's dependencies plus pytest; use `requirements.txt` for the app alone. The first run downloads the embedding model (`all-mpnet-base-v2`, ~438 MB).

> Use `python -m pip` and `python -m uvicorn` rather than `pip.exe` / `uvicorn.exe`: the `.exe` launchers hard-code the path the venv was created at and break if the project folder moves.

### 3. Frontend setup

```powershell
cd ..\frontend
npm install
```

### 4. Configuration (optional)

Every setting has a default. To change one, copy `.env.example` to `.env` in the **project root** and edit it. Real environment variables take precedence over `.env`.

```powershell
Copy-Item .env.example .env
```

---

## Running the Application

You need **three things** running: Ollama, the backend API and the frontend.

### Terminal 1 — Ollama

Ollama usually runs in the background after you install it (look for its icon in the system tray). If it doesn't:

```powershell
ollama serve
```

### Terminal 2 — Backend API

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

On start it loads the embedding model, asks Ollama to load the LLM in the background (the log says `Model gemma:2b is loaded and ready` when it's done), and indexes any files in `data/` that are new or changed since last time. API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

> **Privacy:** keep `--host 127.0.0.1`. With `--host 0.0.0.0` anyone on the same network (e.g. college or hostel Wi-Fi) can query your documents through `/chat`; CORS does not stop tools like curl.

### Terminal 3 — Frontend

```powershell
cd frontend
npm run dev
```

Open the URL Vite prints (usually [http://localhost:5173](http://localhost:5173)). The status in the top right shows **Loading gemma:2b…** until the model is in memory, then **gemma:2b ready**.

---

## Adding Your Documents

**In the app:** click **Add files** (sidebar, under *Library*) or the paperclip next to the message box, or drop files anywhere on the window. Supported: PDF, PowerPoint (`.pptx`), Word (`.docx`), text and Markdown, up to 50 MB each. PDFs and slides are saved in `data/pdfs/`, the rest in `data/notes/`, and indexed right away; the sidebar shows the progress and how many passages each file gave. Adding the same file twice does nothing.

**By copying files:** put them in `data/pdfs/` or `data/notes/` yourself, then click **Check the data folder for changes** under the library (or restart the backend, which does the same). Files you changed are read again, files you deleted leave the index.

**Removing a file:** hover over it in the library and click the bin. It is moved to `data/removed/`, not deleted, so you can put it back.

Only new and changed files are embedded, so updating the library is quick. The first start after updating from an older version reads every file once, to add page numbers and file hashes to the index.

A PDF made of scanned images has no text to search; the library says *No text found* for it. Run it through OCR first (for example "Save as searchable PDF" in a PDF reader).

**Full rebuild from the command line** (stop the backend first; it refuses to run while the backend is up, because two programs writing to the same index at once can leave it empty):

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python reindex.py
```

Inspect the index (optional): chunk count, longest chunk vs. the embedding model's 384-token limit, and the distances retrieval returns for some queries:

```powershell
python -m scripts.debug_vector_store "your question"
```

If you change `EMBEDDING_MODEL`, the backend rebuilds the index with the new model the next time it starts.

---

## API Reference

### `GET /health`

```json
{ "status": "ok" }
```

### `POST /chat/stream` (used by the app)

Request body (same for `/chat`):

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `query` | string | required | The message (whitespace trimmed, 1–8000 characters) |
| `mode` | string | `"rag"` | `"rag"` (My documents) or `"llm"` (General) |
| `top_k` | int | `8` | Chunks to retrieve (1–20; the app sends 4) |
| `history` | list | `[]` | Earlier messages, oldest first: `{"role": "user" \| "assistant", "content": "...", "used_documents": bool}` (max 200) |
| `profile` | object | `null` | `{"name": "...", "about": "..."}` from the Memory panel |

The response is newline-delimited JSON, one event per line:

```json
{"type": "meta", "mode": "rag", "used_documents": true, "sources": [{"source_path": "pdfs/Lecture_7.pdf", "source_type": "pdf", "chunk_index": 4, "page": 3, "file_hash": "...", "ingested_at": "...", "excerpt": "The chain rule says ..."}]}
{"type": "token", "text": "Your notes "}
{"type": "token", "text": "say that ..."}
{"type": "done"}
```

If the model fails after the answer has started, the last line is `{"type": "error", "detail": "..."}`. Invalid requests get HTTP 422.

### `POST /chat`

Same request; the whole answer at once: `{"answer", "context", "sources", "used_documents"}`. Ollama problems (not running, model not pulled, timeout) return HTTP 500 with a `detail` message saying how to fix them.

### `GET /status`

What the app's status pill and sidebar show:

```json
{
  "llm": {"model": "gemma:2b", "state": "ready", "detail": null},
  "documents": {
    "files": [{"path": "pdfs/Lecture_7.pdf", "type": "pdf", "size": 482113, "chunks": 12, "no_text": false, "error": null}],
    "chunks": 12, "indexing": false, "progress": null, "last_indexed_at": "2026-11-30T16:17:01+00:00", "error": null
  },
  "assistant_name": ""
}
```

`llm.state` is `ready`, `loading`, `not_loaded`, `offline` (Ollama not reachable) or `error` (e.g. model not pulled; see `detail`). `documents.files` lists every file in `data/`, with `chunks: 0` until it is indexed; `no_text` is true for a file without extractable text and `error` says why a file couldn't be read. While indexing, `progress` is `{"done", "total", "current"}`.

### `POST /warmup`

Loads the model into memory in the background (the app calls this when it opens). `{"started": true}`

### `POST /documents?name=Lecture_7.pdf`

Adds a file to the library. The request body is the file itself (`Content-Type: application/octet-stream`, no form encoding); `name` is its file name. Returns `{"path": "pdfs/Lecture_7.pdf", "existing": false}` with HTTP 201 and starts indexing it, or HTTP 200 with `"existing": true` if exactly this file is already there. Unsupported types get 415, files over 50 MB 413, empty files 400.

### `DELETE /documents?path=pdfs/Lecture_7.pdf`

Takes a file out of the library: it is moved to `data/removed/` and its passages leave the index. `{"removed": "pdfs/Lecture_7.pdf", "moved_to": "data/removed"}`; 404 if there is no such file in `data/pdfs` or `data/notes`.

### `POST /documents/reindex`

Brings the index up to date with `data/` in the background (HTTP 202): new and changed files are indexed, deleted ones removed. Poll `/status` for `documents.indexing` and `documents.progress`.

### `GET /debug/retrieve?q=...&top_k=5`

Raw retrieval results (chunk text, distances, keyword hits). Only available when `ENABLE_DEBUG_ENDPOINTS=true`.

---

## Backend Modules

| Module | Role |
|--------|------|
| `main.py` | FastAPI app, request validation, CORS, uploads, startup warm-up (embedding model, LLM) and index sync |
| `rag.py` | Hybrid search, relevance gate, follow-up handling, system prompt, conversation window, answers (whole or streamed) |
| `local_llm.py` | Ollama `/api/chat` client with streaming, `keep_alive`, warm-up and load status; clear errors for the usual failures |
| `indexer.py` | Keeps the index in step with `data/` in a background thread: embeds only new or changed files (by hash), drops deleted ones, rebuilds when the embedding model changes |
| `library.py` | Lists the library, saves uploaded files under safe names (never overwriting), moves removed files to `data/removed/` |
| `embeddings.py` | Loads `EMBEDDING_MODEL` and encodes text |
| `store.py` | ChromaDB persistent client, `get_collection()` (never creates it), `query_documents()` |
| `config.py` | Settings from environment variables / `.env` |
| `build_vector_store.py` | Embeds all chunks first, then replaces the collection |
| `reindex.py` | Ingestion + rebuild from the command line |
| `ingestion/run_ingestion.py` | File discovery, parsing, chunking per page, file hashes, JSON export (`source_path` relative to `data/`) |
| `ingestion/parsers.py` | PDF (per page), PowerPoint (per slide, in presentation order, with speaker notes), Word (paragraphs and tables) and text extraction |
| `ingestion/chunker.py` | Token-based, sentence-aware chunker with overlap |

---

## Tests and Debug Scripts

Run the test suite (uses fakes for ChromaDB, the embedding model and Ollama, so nothing else needs to be running):

```powershell
cd backend
python -m pytest
```

Manual scripts, run from `backend/` with the venv activated:

| Command | Purpose |
|---------|---------|
| `python -m scripts.check_ollama` | Checks Ollama is reachable, how long loading the model takes, and that it answers |
| `python -m scripts.debug_vector_store ["query" ...]` | Collection contents, embedding model info, longest chunk, distances and keyword hits per query |
| `python -m scripts.try_rag ["question" ...]` | Runs the full RAG pipeline and prints answer, sources and `used_documents` |

---

## Configuration

Set these as environment variables or in `<project root>/.env` (template: `.env.example`).

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server (`OLLAMA_API_URL` from older `.env` files still works) |
| `OLLAMA_MODEL` | `gemma:2b` | Model used for answers (must be pulled) |
| `OLLAMA_TIMEOUT` | `120` | Seconds to wait for the model to start or continue an answer |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long the model stays in memory after the last request (`-1` = always) |
| `OLLAMA_NUM_CTX` | `8192` | Context window in tokens (instructions + history + excerpts + answer) |
| `OLLAMA_NUM_PREDICT` | `1024` | Longest answer, in tokens |
| `OLLAMA_NUM_PREDICT_DETAILED` | `2048` | Longest answer when you ask for detail or choose **Detailed** in Memory |
| `OLLAMA_NUM_GPU` | unset | Set to `0` to force CPU-only inference |
| `WARMUP_ON_START` | `true` | Load the model when the backend starts |
| `ASSISTANT_NAME` | unset | A name for the assistant |
| `CHAT_HISTORY_CHARS` | `8000` | Characters of earlier conversation sent with each message |
| `EMBEDDING_MODEL` | `all-mpnet-base-v2` | Sentence-transformers model; changing it requires re-indexing |
| `RAG_MAX_DISTANCE` | `0.70` | Max cosine distance for a chunk to count as relevant (without a keyword hit) |
| `RAG_CONTEXT_CHARS` | `4000` | Character budget for the excerpts sent to the model |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Comma-separated browser origins allowed to call the API |
| `ENABLE_DEBUG_ENDPOINTS` | `false` | Enables `GET /debug/retrieve` |
| `OPENAI_API_KEY` | unset | Optional; not used by the local pipeline |

Fixed in code: ChromaDB path `<project root>/chroma_store`, collection `personal_knowledge`, chunk size / overlap 300 / 60 tokens (`backend/ingestion/run_ingestion.py`).

---

## Troubleshooting

| Problem | Likely cause | Fix |
|---------|--------------|-----|
| First answer is slow | The model was being loaded into memory | Wait for **ready** in the status pill. The backend loads it at startup and keeps it for `OLLAMA_KEEP_ALIVE` (30 min); raise that (e.g. `2h` or `-1`) if you take long breaks |
| Answers are too short | Small model (`gemma:2b`), or Concise chosen in Memory | Choose **Detailed** in Memory or ask "explain in detail"; a larger model such as `qwen2.5:7b` or `llama3.1:8b` writes much fuller answers |
| Every answer is slow | Model too large for the computer, or very long chats | Use a smaller model; lower `CHAT_HISTORY_CHARS`; start a new chat |
| Answers say "general knowledge" in My documents mode | Library empty, or nothing relevant enough | Check the library in the sidebar (each file shows its passages); check distances with `python -m scripts.debug_vector_store "question"` and adjust `RAG_MAX_DISTANCE` |
| A file shows *No text found* | Scanned PDF (images only) | Make it searchable with OCR, then add it again |
| "Backend offline" in the app | Backend not running | `python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000` |
| "Ollama offline" / "Ollama isn't running at ..." | Ollama not running | Open the Ollama app or run `ollama serve`, then click the status pill |
| "Model ... isn't pulled" | Model not downloaded | `ollama pull <model>` or set `OLLAMA_MODEL` to a pulled model |
| "Ollama didn't answer within ..." | Model too slow on this machine | Use a smaller model or raise `OLLAMA_TIMEOUT` (keep it below the frontend's 150 s) |
| `reindex.py` says the backend is running | Protection against two programs writing the index | Use **Check the data folder for changes** in the app, or stop the backend first |
| Backend logs "was built with embedding model ..." | `EMBEDDING_MODEL` changed since the last build | Restart the backend (it rebuilds the index) |
| `uvicorn.exe` / `pip.exe` fail with a path error | venv created in another folder | Recreate the venv; use `python -m uvicorn` / `python -m pip` |
| No documents found | Wrong `data/` paths or unsupported files | Add files in the app, or use `data/pdfs/` and `data/notes/` with `.pdf`, `.pptx`, `.docx`, `.txt`, `.md` |
| CORS errors | Frontend on an unexpected port | Add the origin to `CORS_ORIGINS` |

---

## Gitignored Paths

These are excluded from version control (see `.gitignore`):

- `venv/`, `.venv/`, `__pycache__/`, `node_modules/`, `frontend/dist/`
- `.env` and other `.env.*` files (the `.env.example` templates are committed)
- `data/*` (your documents, `data/removed/` and `index_raw.json`; the empty `data/pdfs/` and `data/notes/` folders are kept)
- `chroma_store/` (vector database files)

---

## Roadmap Ideas

- [x] Add and remove documents from the app
- [ ] OCR for scanned PDFs
- [ ] Docker Compose for backend + Ollama + frontend

---

## Author

**TALLA SHREYAS**

Built as a personal knowledge assistant for studying notes, lecture PDFs, and project documentation locally and privately.

---

## License

This project does not include a license file yet. Add one (e.g. MIT) before publishing or sharing publicly.
