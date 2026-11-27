# Personal AI Assistant

A full-stack **Retrieval-Augmented Generation (RAG)** application that lets you chat with your own documents. Put PDFs and notes in a folder, index them locally, and ask questions through a React chat UI backed by FastAPI, ChromaDB vector search and Ollama for local LLM inference.

---

## Features

| Feature | Description |
|--------|-------------|
| **RAG chat mode** | Retrieves relevant chunks from your indexed documents and answers only from them |
| **LLM-only mode** | Bypasses retrieval and answers from the local model's general knowledge |
| **Hybrid search** | Combines semantic (embedding) search with keyword scoring: each query term found as a whole word in a chunk adds 10, found only inside a longer word adds 3 (not BM25) |
| **Relevance gate** | Chunks are used only if they are within `RAG_MAX_DISTANCE` (cosine) or share a word with the question; otherwise the answer comes from general knowledge and the UI marks it as such |
| **Reranking** | Reranks chunks by query terms in the text and file name, and by "pdf"/"slides"/"notes" hints in the question |
| **Source citations** | Shows exactly the files and chunks that were sent to the model |
| **Document ingestion** | Parses PDFs (`.pdf`) and notes (`.txt`, `.md`) from the `data/` folder |
| **Token-aware chunking** | Sentence-aware splitting (300 tokens, 60 overlap) that never drops text |
| **Local-first stack** | Embeddings and generation run on your machine; no cloud API required |
| **Modern chat UI** | React + Vite frontend with light/dark theme, loading states and clear error messages |

---

## Architecture

```mermaid
flowchart LR
    subgraph Frontend
        UI[React Chat UI]
    end

    subgraph Backend
        API[FastAPI /chat]
        RAG[RAG Pipeline]
        LLM[Ollama OLLAMA_MODEL]
        EMB[Sentence Transformers]
        STORE[ChromaDB]
    end

    subgraph Data Pipeline
        FILES[data/pdfs + data/notes]
        ING[Ingestion + Chunker]
        IDX[index_raw.json]
        BUILD[build_vector_store.py]
    end

    UI -->|POST /chat| API
    API --> RAG
    RAG --> STORE
    RAG --> EMB
    RAG --> LLM
    FILES --> ING --> IDX --> BUILD --> STORE
```

**Request flow (RAG mode):**

1. User sends a question from the frontend.
2. Backend runs hybrid search over ChromaDB (semantic + keyword).
3. Chunks that are neither within `RAG_MAX_DISTANCE` nor share a word with the question are dropped. If none are left, the model answers from general knowledge (`used_documents: false`).
4. Remaining chunks are reranked, and whole chunks (labelled with their file name) are added until `RAG_CONTEXT_CHARS` is reached.
5. Ollama answers from those excerpts only (temperature 0.2) and says so when they don't contain the answer.
6. Response includes the answer, the excerpts sent to the model, and the sources of exactly those excerpts.

---

## Tech Stack

| Layer | Technologies |
|-------|----------------|
| **Frontend** | React 19, Vite 7, Axios, custom CSS (glassmorphism-style UI) |
| **Backend** | FastAPI, Uvicorn, Pydantic |
| **Vector DB** | ChromaDB 1.x (persistent local store) |
| **Embeddings** | `sentence-transformers` — `all-mpnet-base-v2` (768-dim) |
| **LLM** | [Ollama](https://ollama.com/) — default model `gemma:2b` |
| **Document parsing** | `pypdf` (PDF), plain text / Markdown readers |
| **Chunking** | `tiktoken` (token-based, sentence-aware) |
| **Config** | Environment variables, optionally from a `.env` file (`python-dotenv`) |

---

## Project Structure

```
personal-ai-assistant/
├── README.md                 # This file
├── .env.example              # All settings with defaults (copy to .env)
├── backend/
│   ├── main.py               # FastAPI app — /health, /chat (and /debug/retrieve if enabled)
│   ├── rag.py                # Hybrid search, relevance gate, reranking, prompt
│   ├── local_llm.py          # Ollama HTTP API client
│   ├── embeddings.py         # Sentence-transformer model (loaded lazily)
│   ├── store.py              # ChromaDB client and collection accessor
│   ├── config.py             # Settings from environment variables / .env
│   ├── build_vector_store.py # Full rebuild: embed chunks and load them into ChromaDB
│   ├── reindex.py            # Ingestion + full rebuild in one command
│   ├── requirements.txt      # Pinned Python dependencies
│   ├── requirements-dev.txt  # + pytest
│   ├── ingestion/
│   │   ├── run_ingestion.py  # Scan data/, parse, chunk → index_raw.json
│   │   ├── parsers.py        # PDF and text file parsers
│   │   └── chunker.py        # Token chunker with overlap
│   ├── tests/                # pytest suite (no Chroma, model or Ollama needed)
│   └── scripts/              # Manual debugging scripts (see below)
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # Main chat interface
│   │   ├── App.css           # Styling (themes, messages, sources)
│   │   └── main.jsx          # React entry point
│   ├── .env.example          # VITE_API_URL, VITE_API_TIMEOUT_MS
│   ├── package.json
│   └── README.md             # Frontend-specific notes
├── data/                     # Your documents (gitignored except the empty folders)
│   ├── pdfs/                 # Place PDF documents here
│   ├── notes/                # Place .txt / .md notes here
│   └── index_raw.json        # Generated by ingestion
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

To use another model you have pulled (e.g. `qwen2.5:3b`), set `OLLAMA_MODEL` in `.env` (see [Configuration](#configuration)).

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

## Adding Your Documents

1. Place files in the correct folders:
   - **PDFs** → `data/pdfs/`
   - **Notes** (`.txt`, `.md`) → `data/notes/`

2. Re-index (parses files into `data/index_raw.json`, then deletes and rebuilds the ChromaDB collection):

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python reindex.py
```

Run it again whenever you add, change or delete documents. It is a full rebuild, so removed files disappear from the index. (The two steps can also be run separately: `python -m ingestion.run_ingestion`, then `python build_vector_store.py`.)

3. Inspect the index (optional): chunk count, longest chunk vs. the embedding model's 384-token limit, and the distances retrieval returns for some queries:

```powershell
python -m scripts.debug_vector_store "your question"
```

If you change `EMBEDDING_MODEL`, re-run `python reindex.py`; the backend logs an error until you do.

---

## Running the Application

You need **three services** running: Ollama, the backend API and the frontend.

### Terminal 1 — Ollama

Ensure Ollama is running (it usually starts as a background service after install):

```powershell
ollama serve
```

### Terminal 2 — Backend API

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

> **Privacy:** keep `--host 127.0.0.1`. With `--host 0.0.0.0` anyone on the same network (e.g. college or hostel Wi-Fi) can query your documents through `/chat`; CORS does not stop tools like curl.

### Terminal 3 — Frontend

```powershell
cd frontend
npm run dev
```

Open the URL Vite prints (usually [http://localhost:5173](http://localhost:5173)).

---

## API Reference

### `GET /health`

Health check.

**Response:**

```json
{ "status": "ok" }
```

### `POST /chat`

Send a chat message.

**Request body:**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `query` | string | required | User question (whitespace trimmed, 1–2000 characters) |
| `top_k` | int | `8` | Number of chunks to retrieve (1–20) |
| `mode` | string | `"rag"` | `"rag"` or `"llm"` |

Invalid requests get HTTP 422. Ollama problems (not running, model not pulled, timeout) return HTTP 500 with a `detail` message saying how to fix them.

**Example:**

```json
{
  "query": "What are my notes about system design?",
  "top_k": 8,
  "mode": "rag"
}
```

**Response:**

```json
{
  "answer": "...",
  "context": "[1] test_note.txt (chunk 0)\n...",
  "sources": [
    {
      "source_path": "notes/test_note.txt",
      "source_type": "note",
      "chunk_index": 0,
      "ingested_at": "2026-11-27T08:10:00.000000+00:00"
    }
  ],
  "used_documents": true
}
```

`sources` lists exactly the chunks in `context`. `used_documents` is `false` in LLM-only mode, when the index is empty, and when no chunk was relevant.

### `GET /debug/retrieve?q=...&top_k=5`

Raw retrieval results (chunk text, distances, keyword hits). Only available when `ENABLE_DEBUG_ENDPOINTS=true`.

---

## Backend Modules

| Module | Role |
|--------|------|
| `main.py` | FastAPI application, request validation, CORS, startup loading of the model and collection |
| `rag.py` | Hybrid search, relevance gate, reranking, context budget, prompt construction |
| `local_llm.py` | Calls the Ollama HTTP API (`/api/generate`) with clear errors for the usual failures |
| `embeddings.py` | Loads `EMBEDDING_MODEL` on first use and encodes text |
| `store.py` | ChromaDB persistent client, `get_collection()`, `query_documents()` |
| `config.py` | Settings from environment variables / `.env` |
| `build_vector_store.py` | Reads `index_raw.json`, embeds chunks, rebuilds the ChromaDB collection |
| `reindex.py` | Runs ingestion and the rebuild |
| `ingestion/run_ingestion.py` | File discovery, parsing, chunking, JSON export (`source_path` relative to `data/`) |
| `ingestion/parsers.py` | PDF and text extraction; assigns `source_type` by folder |
| `ingestion/chunker.py` | Token-based, sentence-aware chunker with overlap |

---

## Frontend

The chat UI (`frontend/src/App.jsx`) provides:

- **RAG mode** — "use my docs" — queries your indexed knowledge base
- **LLM mode** — general answers without retrieval
- **Source chips** — one per file, with the chunk numbers used
- **"general knowledge" badge** — on answers that did not use your documents
- **Light / dark theme** toggle
- **Clear chat** and loading indicators
- **Error messages** when the backend is unreachable, Ollama fails, or a request times out (150 s)

The API URL defaults to `http://localhost:8000`; set `VITE_API_URL` in `frontend/.env.local` to change it (see `frontend/.env.example`).

**Production build:**

```powershell
cd frontend
npm run build
```

Output is written to `frontend/dist/`.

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
| `python -m scripts.debug_vector_store ["query" ...]` | Collection contents, embedding model info, longest chunk, distances and keyword hits per query |
| `python -m scripts.check_ollama` | Checks Ollama is reachable and `OLLAMA_MODEL` answers |
| `python -m scripts.try_rag ["question" ...]` | Runs the full RAG pipeline and prints answer, sources and `used_documents` |

---

## Configuration

Set these as environment variables or in `<project root>/.env` (template: `.env.example`).

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_API_URL` | `http://localhost:11434/api/generate` | Ollama generate endpoint |
| `OLLAMA_MODEL` | `gemma:2b` | Model used for answers (must be pulled) |
| `OLLAMA_TIMEOUT` | `120` | Seconds to wait for one answer |
| `OLLAMA_NUM_GPU` | unset | Set to `0` to force CPU-only inference |
| `EMBEDDING_MODEL` | `all-mpnet-base-v2` | Sentence-transformers model; changing it requires `python reindex.py` |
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
| Answers marked "general knowledge" in RAG mode | Index empty, or no chunk relevant enough | Run `python reindex.py`; check distances with `python -m scripts.debug_vector_store "question"` and adjust `RAG_MAX_DISTANCE` |
| "Can't reach the backend" in the UI | Backend not running | Start `python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000` |
| "Ollama isn't running at ..." | Ollama service stopped | `ollama serve` |
| "Model ... isn't pulled" | Model not downloaded | `ollama pull <model>` or set `OLLAMA_MODEL` to a pulled model |
| "Ollama didn't answer within ..." | Model too slow on this machine | Use a smaller model or raise `OLLAMA_TIMEOUT` (keep it below the frontend's 150 s) |
| Backend logs "was built with embedding model ..." | `EMBEDDING_MODEL` changed since the last build | `python reindex.py` |
| `uvicorn.exe` / `pip.exe` fail with a path error | venv created in another folder | Recreate the venv; use `python -m uvicorn` / `python -m pip` |
| Slow first start | Embedding model download | Wait for `all-mpnet-base-v2` to finish downloading |
| No documents found | Wrong `data/` paths or unsupported files | Use `data/pdfs/` and `data/notes/` with `.pdf`, `.txt`, `.md` |
| CORS errors | Frontend on an unexpected port | Add the origin to `CORS_ORIGINS` |

---

## Gitignored Paths

These are excluded from version control (see `.gitignore`):

- `venv/`, `.venv/`, `__pycache__/`, `node_modules/`, `frontend/dist/`
- `.env` and other `.env.*` files (the `.env.example` templates are committed)
- `data/*` (your documents and `index_raw.json`; the empty `data/pdfs/` and `data/notes/` folders are kept)
- `chroma_store/` (vector database files)

---

## Roadmap Ideas

- [ ] Upload documents from the UI
- [ ] Streaming responses
- [ ] Docker Compose for backend + Ollama + frontend

---

## Author

**TALLA SHREYAS**

Built as a personal knowledge assistant for studying notes, lecture PDFs, and project documentation locally and privately.

---

## License

This project does not include a license file yet. Add one (e.g. MIT) before publishing or sharing publicly.
