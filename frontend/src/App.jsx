import { useCallback, useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from 'react'
import './App.css'
import { getStatus, reindexDocuments, removeDocument, streamChat, uploadDocument, warmUp } from './api.js'
import {
  UPLOADABLE,
  UPLOAD_ACCEPT,
  basename,
  buildHistory,
  chatToMarkdown,
  extension,
  fileSlug,
  restoreChats,
  titleFrom,
  uid,
} from './chat.js'
import Composer from './components/Composer.jsx'
import MemoryDialog from './components/MemoryDialog.jsx'
import { AssistantMessage, UserMessage, Welcome } from './components/Messages.jsx'
import Sidebar from './components/Sidebar.jsx'
import { ArrowDownIcon, DownloadIcon, MenuIcon, MoonIcon, PanelIcon, PlusIcon, SunIcon, UploadIcon } from './icons.jsx'
import { detectName, load, save } from './memory.js'

const KEYS = {
  chats: 'pai.chats.v1',
  active: 'pai.activeChat',
  mode: 'pai.mode',
  theme: 'pai.theme',
  profile: 'pai.profile',
  sidebarHidden: 'pai.sidebarHidden',
}
const MAX_SAVED_CHATS = 40
const TOP_K = 4 // chunks requested per question (the backend looks at twice as many before choosing)
const NO_MESSAGES = []
const ANSWER_LENGTHS = ['concise', 'balanced', 'detailed']

// Narrow screens show the sidebar as a drawer; wide ones keep it beside the chat (it can be hidden).
const narrowQuery = window.matchMedia?.('(max-width: 860px)')
const subscribeNarrow = (onChange) => {
  narrowQuery?.addEventListener('change', onChange)
  return () => narrowQuery?.removeEventListener('change', onChange)
}
const isNarrow = () => Boolean(narrowQuery?.matches)

const listNames = (names) =>
  names.length === 1 ? names[0] : names.length === 2 ? `${names[0]} and ${names[1]}` : `${names.length} files`

/** What to say when indexing finishes: which added files are ready, or how big the library is. */
function indexingResult(documents, pending, mode) {
  if (documents.error) return `Indexing failed: ${documents.error}`
  if (!pending) return null
  const byPath = new Map(documents.files.map((file) => [file.path, file]))
  const names = (test) => pending.paths.filter((path) => test(byPath.get(path))).map(basename)
  const ready = names((file) => file?.chunks > 0)
  const empty = names((file) => file?.no_text)
  const broken = names((file) => file?.error)
  const parts = []
  if (ready.length) {
    const verb = ready.length === 1 ? 'is' : 'are'
    parts.push(
      mode === 'llm'
        ? `${listNames(ready)} ${verb} ready. Switch to My documents to ask about ${ready.length === 1 ? 'it' : 'them'}.`
        : `${listNames(ready)} ${verb} ready to ask about.`,
    )
  }
  if (empty.length) parts.push(`No text found in ${listNames(empty)}. Scanned PDFs need OCR first.`)
  if (broken.length) parts.push(`Couldn't read ${listNames(broken)}.`)
  if (!parts.length) {
    const count = documents.files.filter((file) => file.chunks > 0).length
    const chunks = documents.chunks
    parts.push(`Library up to date: ${chunks} ${chunks === 1 ? 'passage' : 'passages'} from ${count} ${count === 1 ? 'file' : 'files'}.`)
  }
  return parts.join(' ')
}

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
      <span className="status-text">{text}</span>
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
  const [profile, setProfile] = useState(() => {
    const saved = { name: '', about: '', ...load(KEYS.profile, {}) }
    return { ...saved, length: ANSWER_LENGTHS.includes(saved.length) ? saved.length : 'balanced' }
  })
  const [hour] = useState(() => new Date().getHours())
  const [status, setStatus] = useState(null)
  const [backendDown, setBackendDown] = useState(false)
  const [streamingId, setStreamingId] = useState(null)
  const [toast, setToast] = useState(null)
  const [memoryOpen, setMemoryOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false) // the drawer on narrow screens
  const [sidebarHidden, setSidebarHidden] = useState(() => load(KEYS.sidebarHidden, false) === true) // wide screens
  const [focusKey, setFocusKey] = useState(0)
  const [uploads, setUploads] = useState([])
  const [dragging, setDragging] = useState(false)
  const [atBottom, setAtBottom] = useState(true)
  const narrow = useSyncExternalStore(subscribeNarrow, isNarrow)

  const chatsRef = useRef(chats) // the latest chats, for event handlers
  const abortRef = useRef(null)
  const scrollerRef = useRef(null)
  const fileInputRef = useRef(null)
  const stickToBottomRef = useRef(true)
  const indexingRef = useRef(false) // the library was being indexed at the last status check
  const announceRef = useRef(null) // {paths}: report on these files when the indexing running now finishes
  const modeRef = useRef(mode)
  const pollRef = useRef(null)

  const activeChat = chats.find((chat) => chat.id === activeId) ?? null
  const messages = activeChat?.messages ?? NO_MESSAGES
  const assistantName = status?.assistant_name || '' // ASSISTANT_NAME in the backend's .env
  const appName = assistantName || 'Personal AI Assistant'
  const showToast = (text, undo) => setToast({ id: uid(), text, undo })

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
    modeRef.current = mode
    save(KEYS.mode, mode)
  }, [mode])
  useEffect(() => {
    save(KEYS.profile, profile)
  }, [profile])
  useEffect(() => {
    save(KEYS.sidebarHidden, sidebarHidden)
  }, [sidebarHidden])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    save(KEYS.theme, theme)
  }, [theme])
  const activeTitle = activeChat?.title
  useEffect(() => {
    document.title = activeTitle ? `${activeTitle} – ${appName}` : appName
  }, [activeTitle, appName])

  // Model and library status. Opening the page also loads the model, so the first answer is quick.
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

        const indexing = Boolean(next.documents?.indexing)
        if (indexingRef.current && !indexing) {
          const text = indexingResult(next.documents, announceRef.current, modeRef.current)
          if (text) setToast({ id: uid(), text })
          announceRef.current = null
        }
        indexingRef.current = indexing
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
    const timer = setTimeout(() => setToast(null), toast.undo ? 8000 : 6000)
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
      showToast(`Saved to memory: your name is ${name}.`, () => setProfile((p) => ({ ...p, name: previousName })))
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
      { query, mode, top_k: TOP_K, history, profile: memory.name || memory.about || memory.length !== 'balanced' ? memory : null },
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

  // Ask the question before this answer again: "Try again" after an error, or "Regenerate".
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
    showToast('Chat deleted.', () =>
      setChats((previous) => {
        const next = previous.filter((c) => c.id !== id)
        next.splice(Math.min(index, next.length), 0, removed)
        return next
      }),
    )
  }

  const deleteAllChats = () => {
    const previous = chatsRef.current
    stop()
    setChats([])
    setActiveId(null)
    setMemoryOpen(false)
    showToast('All chats deleted.', () => setChats(previous))
  }

  const saveMemory = (next) => {
    setProfile(next)
    setMemoryOpen(false)
    showToast('Memory saved.')
  }

  const exportChat = () => {
    if (!activeChat) return
    const blob = new Blob([chatToMarkdown(activeChat, assistantName || 'Assistant')], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${fileSlug(activeChat.title)}.md`
    document.body.append(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  // ---- Library: add, remove, re-check -------------------------------------------------------

  const addFiles = async (fileList) => {
    const files = [...fileList]
    const accepted = files.filter((file) => UPLOADABLE.test(file.name))
    const skipped = files.filter((file) => !UPLOADABLE.test(file.name)).map((file) => file.name)
    if (!accepted.length) {
      showToast(`Can't add ${listNames(skipped)}. The library takes PDF, PowerPoint (.pptx), Word (.docx), text and Markdown files.`)
      return
    }
    const queued = accepted.map((file) => ({ id: uid(), file }))
    setUploads((current) => [
      ...current,
      ...queued.map(({ id, file }) => ({ id, name: file.name, type: extension(file.name), progress: 0 })),
    ])

    const added = []
    const already = []
    const failed = []
    for (const item of queued) {
      try {
        const { path, existing } = await uploadDocument(item.file, (progress) =>
          setUploads((current) => current.map((u) => (u.id === item.id ? { ...u, progress } : u))),
        )
        if (existing) already.push(basename(path))
        else added.push(path)
      } catch (error) {
        failed.push(`${item.file.name} (${error.message})`)
      } finally {
        setUploads((current) => current.filter((u) => u.id !== item.id))
      }
    }

    const parts = []
    if (added.length) {
      parts.push(`Added ${listNames(added.map(basename))} to your library. Reading ${added.length === 1 ? 'it' : 'them'} now…`)
      indexingRef.current = true
      announceRef.current = { paths: [...(announceRef.current?.paths ?? []), ...added] }
    }
    if (already.length) parts.push(`${listNames(already)} ${already.length === 1 ? 'is' : 'are'} already in your library.`)
    if (failed.length) parts.push(`Couldn't add ${failed.join('; ')}.`)
    if (skipped.length) parts.push(`Skipped ${listNames(skipped)}: not a supported file type.`)
    showToast(parts.join(' '))
    if (added.length) pollRef.current?.()
  }

  const openFilePicker = () => fileInputRef.current?.click()

  const removeFile = async (path) => {
    try {
      await removeDocument(path)
      indexingRef.current = true
      showToast(`Removed ${basename(path)} from your library. The file is in data/removed if you need it back.`)
      pollRef.current?.()
    } catch (error) {
      showToast(`Couldn't remove ${basename(path)}: ${error.message}`)
    }
  }

  const reindex = async () => {
    try {
      await reindexDocuments()
      indexingRef.current = true
      announceRef.current = { paths: announceRef.current?.paths ?? [] }
      setStatus((s) => s && { ...s, documents: { ...s.documents, indexing: true, error: null, progress: null } })
      pollRef.current?.()
    } catch {
      showToast("Couldn't check the library: the backend isn't reachable.")
    }
  }

  const retryWarmUp = () => {
    warmUp()
      .catch(() => {})
      .finally(() => pollRef.current?.())
  }

  // Files dropped anywhere on the window go to the library.
  const onDropFiles = useEffectEvent((files) => addFiles(files))
  useEffect(() => {
    let depth = 0
    const hasFiles = (e) => Array.from(e.dataTransfer?.types ?? []).includes('Files')
    const enter = (e) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      depth += 1
      setDragging(true)
    }
    const over = (e) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      e.dataTransfer.dropEffect = 'copy'
    }
    const leave = (e) => {
      if (!hasFiles(e)) return
      depth = Math.max(0, depth - 1)
      if (depth === 0) setDragging(false)
    }
    const drop = (e) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      depth = 0
      setDragging(false)
      if (e.dataTransfer.files.length) onDropFiles(e.dataTransfer.files)
    }
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragover', over)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragover', over)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [])

  // Esc closes the drawer, or stops an answer that is being written.
  const onEscape = useEffectEvent(() => {
    if (memoryOpen) return // the dialog closes itself
    if (sidebarOpen) setSidebarOpen(false)
    else stop()
  })
  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented) onEscape()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const jumpToEnd = () => {
    const scroller = scrollerRef.current
    stickToBottomRef.current = true
    scroller?.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' })
  }

  const streaming = Boolean(streamingId)

  return (
    <div className={`app${sidebarHidden ? ' sidebar-hidden' : ''}`} data-mode={mode}>
      <Sidebar
        open={sidebarOpen}
        inert={narrow ? !sidebarOpen : sidebarHidden}
        appName={appName}
        mode={mode}
        streaming={streaming}
        chats={chats}
        activeId={activeId}
        documents={status?.documents}
        uploads={uploads}
        profileName={profile.name}
        onClose={() => setSidebarOpen(false)}
        onCollapse={() => setSidebarHidden(true)}
        onNewChat={() => showChat(null)}
        onSelectChat={showChat}
        onDeleteChat={deleteChat}
        onAddFiles={openFilePicker}
        onRemoveFile={removeFile}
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
            aria-label="Show chats and library"
          >
            <MenuIcon />
          </button>
          {sidebarHidden && (
            <span className="topbar-rail">
              <button type="button" className="icon-button" onClick={() => setSidebarHidden(false)} aria-label="Show sidebar" title="Show sidebar">
                <PanelIcon />
              </button>
              <button type="button" className="icon-button" onClick={() => showChat(null)} aria-label="New chat" title="New chat">
                <PlusIcon />
              </button>
            </span>
          )}
          <h1 className="topbar-title">{activeChat?.title ?? 'New chat'}</h1>
          <StatusPill status={status} backendDown={backendDown} onRetry={retryWarmUp} />
          {activeChat && (
            <button type="button" className="icon-button" onClick={exportChat} aria-label="Download this chat" title="Download as Markdown">
              <DownloadIcon />
            </button>
          )}
          <button
            type="button"
            className="icon-button"
            onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
            aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'}
            title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
          >
            {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
          </button>
        </header>

        <main
          className="conversation"
          ref={scrollerRef}
          onScroll={(e) => {
            const el = e.currentTarget
            const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80
            stickToBottomRef.current = near
            setAtBottom(near)
          }}
        >
          <div className="column">
            {messages.length === 0 ? (
              <Welcome
                mode={mode}
                hour={hour}
                name={profile.name}
                documents={status?.documents}
                uploading={uploads.length > 0}
                onPick={(text) => send(text)}
                onAddFiles={openFilePicker}
                onReindex={reindex}
              />
            ) : (
              messages.map((message, i) => {
                if (message.role === 'user') return <UserMessage key={message.id} message={message} />
                const latest = i === messages.length - 1
                return (
                  <AssistantMessage
                    key={message.id}
                    message={message}
                    onRetry={latest ? retry : undefined}
                    onRegenerate={latest && !streaming ? retry : undefined}
                  />
                )
              })
            )}
          </div>
        </main>

        <div className="composer-area">
          {!atBottom && messages.length > 0 && (
            <button type="button" className="jump-button" onClick={jumpToEnd} aria-label="Scroll to the latest message">
              <ArrowDownIcon size={18} />
            </button>
          )}
          <Composer
            mode={mode}
            onModeChange={setMode}
            onSend={(text) => send(text)}
            onStop={stop}
            onAttach={openFilePicker}
            streaming={streaming}
            focusKey={`${activeId}:${focusKey}`}
          />
          <p className="footnote">
            Runs on this computer{status?.llm?.model ? ` with ${status.llm.model}` : ''}. Chats and memory stay in this browser.
          </p>
        </div>
      </div>

      <input
        ref={fileInputRef}
        type="file"
        multiple
        accept={UPLOAD_ACCEPT}
        hidden
        onChange={(e) => {
          if (e.target.files?.length) addFiles(e.target.files)
          e.target.value = '' // the same file can be picked again later
        }}
      />

      {dragging && (
        <div className="drop-overlay" aria-hidden="true">
          <div className="drop-card">
            <UploadIcon size={30} />
            <p className="drop-title">Drop to add to your library</p>
            <p>PDF, PowerPoint, Word, text and Markdown files</p>
          </div>
        </div>
      )}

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
