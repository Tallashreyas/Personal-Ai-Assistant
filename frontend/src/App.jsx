import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'
import { getStatus, reindexDocuments, streamChat, warmUp } from './api.js'
import { buildHistory, restoreChats, titleFrom, uid } from './chat.js'
import Composer from './components/Composer.jsx'
import MemoryDialog from './components/MemoryDialog.jsx'
import { AssistantMessage, UserMessage, Welcome } from './components/Messages.jsx'
import Sidebar from './components/Sidebar.jsx'
import { MenuIcon, MoonIcon, SunIcon } from './icons.jsx'
import { detectName, load, save } from './memory.js'

const KEYS = {
  chats: 'pai.chats.v1',
  active: 'pai.activeChat',
  mode: 'pai.mode',
  theme: 'pai.theme',
  profile: 'pai.profile',
}
const MAX_SAVED_CHATS = 40
const TOP_K = 4 // chunks requested per question (the backend looks at twice as many before choosing)
const NO_MESSAGES = []

function StatusPill({ status, backendDown, onRetry }) {
  let tone = 'waiting'
  let text = 'Connecting…'
  let detail = 'Checking the backend and the model.'
  let retry = false
  if (backendDown) {
    tone = 'problem'
    text = 'Backend offline'
    detail = 'Start it from the backend folder: python -m uvicorn main:app --host 127.0.0.1 --port 8000'
  } else if (status?.llm) {
    const { state, model } = status.llm
    if (state === 'ready') {
      tone = 'ready'
      text = `${model} ready`
      detail = 'The model is loaded, so answers start right away.'
    } else if (state === 'loading' || state === 'not_loaded') {
      text = `Loading ${model}…`
      detail = 'Loading the model into memory. This happens once; answers are fast afterwards.'
    } else {
      tone = 'problem'
      text = state === 'offline' ? 'Ollama offline' : 'Model problem'
      detail = `${status.llm.detail || ''} Click to try again.`.trim()
      retry = true
    }
  }
  const content = (
    <>
      <span className="status-dot" aria-hidden="true" />
      {text}
    </>
  )
  return retry ? (
    <button type="button" className={`status status-${tone}`} title={detail} onClick={onRetry}>{content}</button>
  ) : (
    <span className={`status status-${tone}`} title={detail} role="status">{content}</span>
  )
}

export default function App() {
  const [chats, setChats] = useState(() => restoreChats(load(KEYS.chats, [])))
  const [activeId, setActiveId] = useState(() => load(KEYS.active, null))
  const [mode, setMode] = useState(() => (load(KEYS.mode, 'rag') === 'llm' ? 'llm' : 'rag'))
  const [theme, setTheme] = useState(
    () => load(KEYS.theme, null) ?? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  )
  const [profile, setProfile] = useState(() => ({ name: '', about: '', ...load(KEYS.profile, {}) }))
  const [hour] = useState(() => new Date().getHours())
  const [status, setStatus] = useState(null)
  const [backendDown, setBackendDown] = useState(false)
  const [streamingId, setStreamingId] = useState(null)
  const [toast, setToast] = useState(null)
  const [memoryOpen, setMemoryOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [focusKey, setFocusKey] = useState(0)

  const chatsRef = useRef(chats) // the latest chats, for event handlers
  const abortRef = useRef(null)
  const scrollerRef = useRef(null)
  const stickToBottomRef = useRef(true)
  const indexingRef = useRef(false)
  const pollRef = useRef(null)

  const activeChat = chats.find((chat) => chat.id === activeId) ?? null
  const messages = activeChat?.messages ?? NO_MESSAGES

  useEffect(() => {
    chatsRef.current = chats
  }, [chats])
  useEffect(() => {
    if (!streamingId) save(KEYS.chats, chats.slice(0, MAX_SAVED_CHATS)) // not on every streamed word
  }, [chats, streamingId])
  useEffect(() => {
    save(KEYS.active, activeId)
  }, [activeId])
  useEffect(() => {
    save(KEYS.mode, mode)
  }, [mode])
  useEffect(() => {
    save(KEYS.profile, profile)
  }, [profile])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    save(KEYS.theme, theme)
  }, [theme])

  // Model and document status. Opening the page also loads the model, so the first answer is quick.
  useEffect(() => {
    let cancelled = false
    let running = false
    let timer = null
    let warmUpRequested = false

    const poll = async () => {
      if (running) return
      running = true
      clearTimeout(timer)
      let delay = 30000
      try {
        const next = await getStatus()
        if (cancelled) return
        setStatus(next)
        setBackendDown(false)
        const llm = next.llm?.state
        if (llm === 'not_loaded' && !warmUpRequested && document.visibilityState === 'visible') {
          warmUpRequested = true
          warmUp().catch(() => {})
        }
        if (llm === 'ready') warmUpRequested = false
        if (llm === 'loading' || llm === 'not_loaded' || next.documents?.indexing) delay = 1500
        else if (llm === 'offline' || llm === 'error') delay = 5000

        if (indexingRef.current && !next.documents?.indexing) {
          const { error, chunks, files } = next.documents
          const count = files.length
          setToast({
            id: uid(),
            text: error
              ? `Re-indexing failed: ${error}`
              : `Indexed ${chunks} passages from ${count} ${count === 1 ? 'file' : 'files'}.`,
          })
        }
        indexingRef.current = Boolean(next.documents?.indexing)
      } catch {
        if (cancelled) return
        setBackendDown(true)
        delay = 4000
      } finally {
        running = false
      }
      if (!cancelled) timer = setTimeout(poll, delay)
    }

    pollRef.current = poll
    poll()
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') poll()
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => {
      cancelled = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [])

  useEffect(() => {
    if (!toast) return undefined
    const timer = setTimeout(() => setToast(null), toast.undo ? 8000 : 5000)
    return () => clearTimeout(timer)
  }, [toast])

  // Follow the answer as it is written, unless the reader has scrolled up.
  useEffect(() => {
    const scroller = scrollerRef.current
    if (scroller && stickToBottomRef.current) scroller.scrollTop = scroller.scrollHeight
  }, [messages])

  const updateMessage = useCallback((chatId, messageId, patch) => {
    setChats((previous) =>
      previous.map((chat) =>
        chat.id !== chatId
          ? chat
          : {
              ...chat,
              messages: chat.messages.map((m) =>
                m.id === messageId ? { ...m, ...(typeof patch === 'function' ? patch(m) : patch) } : m,
              ),
            },
      ),
    )
  }, [])

  const send = (rawText, { chatId = activeId, baseMessages } = {}) => {
    const query = rawText.trim()
    if (!query || streamingId) return false

    const existing = chatsRef.current.find((chat) => chat.id === chatId)
    const chat = existing ?? { id: uid(), title: titleFrom(query), messages: [], createdAt: Date.now() }
    const before = baseMessages ?? chat.messages
    const history = buildHistory(before)

    // "My name is ..." is saved to memory, so the assistant knows the name in every chat.
    let memory = profile
    const name = detectName(query)?.slice(0, 60)
    if (name && name !== profile.name) {
      const previousName = profile.name
      memory = { ...profile, name }
      setProfile(memory)
      setToast({
        id: uid(),
        text: `Saved to memory: your name is ${name}.`,
        undo: () => setProfile((p) => ({ ...p, name: previousName })),
      })
    }

    const question = { id: uid(), role: 'user', content: query, createdAt: Date.now() }
    const answer = {
      id: uid(),
      role: 'assistant',
      content: '',
      mode,
      status: 'streaming',
      usedDocuments: null,
      sources: [],
      createdAt: Date.now(),
    }
    setChats((previous) => [
      { ...chat, title: before.length ? chat.title : titleFrom(query), messages: [...before, question, answer], updatedAt: Date.now() },
      ...previous.filter((c) => c.id !== chat.id),
    ])
    setActiveId(chat.id)
    setStreamingId(answer.id)
    stickToBottomRef.current = true

    const controller = new AbortController()
    abortRef.current = controller
    const update = (patch) => updateMessage(chat.id, answer.id, patch)
    streamChat(
      { query, mode, top_k: TOP_K, history, profile: memory.name || memory.about ? memory : null },
      {
        signal: controller.signal,
        onMeta: (meta) => update({ mode: meta.mode, usedDocuments: meta.used_documents, sources: meta.sources ?? [] }),
        onToken: (piece) => update((m) => ({ content: m.content + piece })),
      },
    )
      .then(() => update({ status: 'done' }))
      .catch((error) => {
        if (controller.signal.aborted) return update({ status: 'stopped' })
        update({ status: 'error', error: error.message || String(error) })
        pollRef.current?.() // show what went wrong (e.g. Ollama offline) in the status pill right away
      })
      .finally(() => {
        abortRef.current = null
        setStreamingId(null)
      })
    return true
  }

  const stop = () => abortRef.current?.abort()

  const retry = (answerId) => {
    const chat = chatsRef.current.find((c) => c.id === activeId)
    const index = chat?.messages.findIndex((m) => m.id === answerId) ?? -1
    const question = chat?.messages[index - 1]
    if (index < 1 || question?.role !== 'user') return
    send(question.content, { chatId: chat.id, baseMessages: chat.messages.slice(0, index - 1) })
  }

  const showChat = (id) => {
    setActiveId(id)
    setSidebarOpen(false)
    stickToBottomRef.current = true
    setFocusKey((k) => k + 1)
  }

  const deleteChat = (id) => {
    const index = chatsRef.current.findIndex((c) => c.id === id)
    const removed = chatsRef.current[index]
    if (!removed) return
    if (removed.messages.some((m) => m.id === streamingId)) stop()
    setChats((previous) => previous.filter((c) => c.id !== id))
    if (id === activeId) setActiveId(null)
    setToast({
      id: uid(),
      text: 'Chat deleted.',
      undo: () =>
        setChats((previous) => {
          const next = previous.filter((c) => c.id !== id)
          next.splice(Math.min(index, next.length), 0, removed)
          return next
        }),
    })
  }

  const deleteAllChats = () => {
    const previous = chatsRef.current
    stop()
    setChats([])
    setActiveId(null)
    setMemoryOpen(false)
    setToast({ id: uid(), text: 'All chats deleted.', undo: () => setChats(previous) })
  }

  const saveMemory = (next) => {
    setProfile(next)
    setMemoryOpen(false)
    setToast({ id: uid(), text: 'Memory saved.' })
  }

  const reindex = async () => {
    try {
      await reindexDocuments()
      indexingRef.current = true
      setStatus((s) => s && { ...s, documents: { ...s.documents, indexing: true, error: null } })
      pollRef.current?.()
    } catch {
      setToast({ id: uid(), text: "Couldn't start re-indexing: the backend isn't reachable." })
    }
  }

  const retryWarmUp = () => {
    warmUp()
      .catch(() => {})
      .finally(() => pollRef.current?.())
  }

  return (
    <div className="app">
      <Sidebar
        open={sidebarOpen}
        chats={chats}
        activeId={activeId}
        documents={status?.documents}
        memoryName={profile.name}
        onClose={() => setSidebarOpen(false)}
        onNewChat={() => showChat(null)}
        onSelectChat={showChat}
        onDeleteChat={deleteChat}
        onReindex={reindex}
        onOpenMemory={() => setMemoryOpen(true)}
      />
      {sidebarOpen && <div className="scrim" onClick={() => setSidebarOpen(false)} aria-hidden="true" />}

      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="icon-button menu-button"
            onClick={() => setSidebarOpen(true)}
            aria-label="Show chats and documents"
          >
            <MenuIcon />
          </button>
          <h1 className="topbar-title">{activeChat?.title ?? 'New chat'}</h1>
          <StatusPill status={status} backendDown={backendDown} onRetry={retryWarmUp} />
          <button
            type="button"
            className="icon-button"
            onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
            aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'}
          >
            {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
          </button>
        </header>

        <main
          className="conversation"
          ref={scrollerRef}
          onScroll={(e) => {
            const el = e.currentTarget
            stickToBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
          }}
        >
          <div className="column">
            {messages.length === 0 ? (
              <Welcome
                mode={mode}
                hour={hour}
                name={profile.name}
                documents={status?.documents}
                onPick={(text) => send(text)}
                onReindex={reindex}
              />
            ) : (
              messages.map((message, i) =>
                message.role === 'user' ? (
                  <UserMessage key={message.id} message={message} />
                ) : (
                  <AssistantMessage
                    key={message.id}
                    message={message}
                    onRetry={i === messages.length - 1 ? retry : undefined}
                  />
                ),
              )
            )}
          </div>
        </main>

        <div className="composer-area">
          <Composer
            mode={mode}
            onModeChange={setMode}
            onSend={(text) => send(text)}
            onStop={stop}
            streaming={Boolean(streamingId)}
            focusKey={`${activeId}:${focusKey}`}
          />
          <p className="footnote">
            Runs on this computer{status?.llm?.model ? ` with ${status.llm.model}` : ''}. Chats and memory are saved in
            this browser.
          </p>
        </div>
      </div>

      {toast && (
        <div className="toast" role="status" key={toast.id}>
          <span>{toast.text}</span>
          {toast.undo && (
            <button
              type="button"
              onClick={() => {
                toast.undo()
                setToast(null)
              }}
            >
              Undo
            </button>
          )}
        </div>
      )}

      {memoryOpen && (
        <MemoryDialog
          profile={profile}
          chatCount={chats.length}
          onSave={saveMemory}
          onClose={() => setMemoryOpen(false)}
          onDeleteAllChats={deleteAllChats}
        />
      )}
    </div>
  )
}
