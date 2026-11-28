# Frontend for Personal AI Assistant

The React + Vite chat app for the Personal AI Assistant. It talks to the FastAPI backend in `../backend`.

## What is included

- `src/App.jsx`: app state: chats, the two modes, memory, model status, streaming answers
- `src/components/`: sidebar (chats, documents, memory), messages and welcome screen, composer, memory dialog
- `src/api.js`: backend calls; `streamChat()` reads the answer as it is written (`POST /chat/stream`)
- `src/Markdown.jsx`: a small, safe Markdown renderer for answers (lists, tables, code blocks with Copy)
- `src/chat.js`, `src/memory.js`: chat helpers, saving to this browser, picking up "my name is …"
- `src/index.css`: colours and fonts (light and dark); `src/App.css`: layout and components

## Development

```powershell
cd frontend
npm install
npm run dev
```

Then open the URL Vite prints, usually `http://localhost:5173`.

## Build

```powershell
npm run build
```

This writes the optimized app to `dist/`.

## Notes

- **Two modes**, switched under the message box: **My documents** answers from your indexed notes and PDFs and lists
  the sources; **General** answers from the model's general knowledge. Each answer is marked with where it came from.
- **Memory**: the assistant gets the recent conversation with every message, so it remembers what you said earlier
  in the chat. Your name and a few lines about you (the Memory panel) are added to every chat. "My name is …" in a
  message is saved there automatically, with Undo.
- Chats, memory, the mode and the theme are saved in this browser (`localStorage`).
- When the page opens it asks the backend to load the model, so the first answer doesn't wait for it. The status
  in the top right shows whether the model is ready.
- The backend URL defaults to `http://localhost:8000`. Override it with `VITE_API_URL` in `frontend/.env.local`
  (see `.env.example`). An answer is abandoned if nothing arrives for 150 s (`VITE_API_TIMEOUT_MS`).
- Fonts are ones already on the computer: Bahnschrift (ships with Windows) for headings, Segoe UI for text.
