# Frontend for Personal AI Assistant

The React + Vite chat app for the Personal AI Assistant. It talks to the FastAPI backend in `../backend`.

## What is included

- `src/App.jsx`: app state: chats, the two modes, memory, model status, streaming answers, adding files
- `src/components/`: the sidebar (chats, library, memory), messages and the welcome screen, the composer with
  the mode switch, the memory dialog, and `Orb.jsx`, the assistant's animated face
- `src/api.js`: backend calls; `streamChat()` reads the answer as it is written (`POST /chat/stream`),
  `uploadDocument()` and `removeDocument()` manage the library
- `src/Markdown.jsx`: a small, safe Markdown renderer for answers (lists, tables, code blocks with Copy);
  `src/highlight.js` colours the code
- `src/chat.js`, `src/memory.js`: chat helpers (history, sources, date groups, search, Markdown export),
  saving to this browser, picking up "my name is …"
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

- **Two modes**, switched under the message box: **My documents** answers from your library and lists the
  pages it used (click a source to read the passages); **General** answers from the model's general knowledge.
  The whole app takes on the mode's colour: blue and cyan for documents, amber and orange for general.
- **Library**: add files with **Add files**, the paperclip, or by dropping them on the window (PDF, PowerPoint,
  Word, text, Markdown). Each file shows how many passages were indexed; removing one moves it to `data/removed`.
- **Memory**: the assistant gets the recent conversation with every message, so it remembers what you said earlier
  in the chat. Your name and a few lines about you (the Memory panel) are added to every chat. "My name is …" in a
  message is saved there automatically, with Undo.
- **Keyboard**: Enter sends, Shift+Enter adds a line, Esc stops an answer (or closes the sidebar on a phone).
- Chats (grouped by day, searchable, downloadable as Markdown), memory, the mode, the theme and whether the
  sidebar is hidden are saved in this browser (`localStorage`).
- When the page opens it asks the backend to load the model, so the first answer doesn't wait for it. The status
  in the top right shows whether the model is ready.
- The backend URL defaults to `http://localhost:8000`. Override it with `VITE_API_URL` in `frontend/.env.local`
  (see `.env.example`). An answer is abandoned if nothing arrives for 150 s (`VITE_API_TIMEOUT_MS`).
- Fonts are ones already on the computer (nothing is downloaded): Segoe UI Variable on Windows 11, Segoe UI on
  Windows 10, Inter or the system font elsewhere, and Cascadia Code for code.
- Motion is limited to the orb and small transitions, and switches off when the system asks for reduced motion.
