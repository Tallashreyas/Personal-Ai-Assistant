# Frontend for Personal AI Assistant

This folder contains the React + Vite frontend for the Personal AI Assistant.
It provides a modern chat interface for asking questions in both RAG mode and LLM mode.

## What is included

- `src/App.jsx` — main chat UI, handles user input and displays assistant responses
- `src/main.jsx` — app entrypoint that mounts React into the page
- `src/App.css` — custom styling for the app with a modern, glassmorphism-inspired design
- `index.html` — Vite app shell
- `package.json` — frontend dependencies and scripts

## Development

Install dependencies and start the frontend development server:

```powershell
cd frontend
npm install
npm run dev
```

Then open the local URL shown by Vite, usually:

- `http://localhost:5173`

## Build

To create a production build:

```powershell
cd frontend
npm run build
```

This generates a `dist/` folder with the optimized frontend assets.

## Notes

- The frontend talks to the backend at `http://localhost:8000` by default. Override it with
  `VITE_API_URL` in `frontend/.env.local` (see `.env.example`).
- Requests time out after 150 s (`VITE_API_TIMEOUT_MS`). Keep this above the backend's `OLLAMA_TIMEOUT`.
- Answers marked **general knowledge** did not use your documents (LLM mode, or no relevant chunk found).
- The chat UI supports two modes:
  - `RAG` mode: searches your documents and answers using relevant context
  - `LLM` mode: answers directly from the model without retrieval
- Keep the backend running while using the frontend so responses appear correctly.
