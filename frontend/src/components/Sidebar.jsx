import { useEffect, useState } from 'react'
import { basename, groupChats, prettyName } from '../chat.js'
import { CloseIcon, PanelIcon, PlusIcon, RefreshIcon, SearchIcon, TrashIcon, UploadIcon, UserIcon } from '../icons.jsx'
import Orb from './Orb.jsx'
import TypeBadge from './TypeBadge.jsx'

function fileNote(file, indexing) {
  if (file.error) return { text: "Couldn't read this file", tone: 'problem', title: file.error }
  if (file.no_text) return { text: 'No text found (scanned?)', tone: 'wait', title: 'This file has no selectable text, so it can’t be searched.' }
  if (file.chunks > 0) return { text: `${file.chunks} ${file.chunks === 1 ? 'passage' : 'passages'}` }
  return { text: indexing ? 'Indexing…' : 'Not indexed yet', tone: 'wait' }
}

function ChatList({ chats, activeId, onSelectChat, onDeleteChat }) {
  const [query, setQuery] = useState('')
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60000) // keeps "Today" and "Yesterday" right
    return () => clearInterval(timer)
  }, [])
  const groups = groupChats(chats, query, now)

  return (
    <nav className="chat-list" aria-label="Your chats">
      {chats.length > 0 && (
        <label className="search">
          <SearchIcon size={16} />
          <span className="visually-hidden">Search chats</span>
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search chats" />
        </label>
      )}
      {chats.length === 0 && <p className="sidebar-empty">Your conversations will appear here.</p>}
      {chats.length > 0 && groups.length === 0 && <p className="sidebar-empty">No chats match “{query.trim()}”.</p>}
      {groups.map((group) => (
        <section key={group.label} className="chat-group" aria-label={group.label}>
          <h3 className="sidebar-heading">{group.label}</h3>
          <ul>
            {group.chats.map((chat) => (
              <li key={chat.id} className={chat.id === activeId ? 'is-active' : undefined}>
                <button
                  type="button"
                  className="chat-link"
                  onClick={() => onSelectChat(chat.id)}
                  aria-current={chat.id === activeId ? 'page' : undefined}
                  title={chat.title}
                >
                  {chat.title}
                </button>
                <button
                  type="button"
                  className="icon-button chat-delete"
                  onClick={() => onDeleteChat(chat.id)}
                  aria-label={`Delete chat: ${chat.title}`}
                >
                  <TrashIcon size={15} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  )
}

function Library({ documents, uploads, onAddFiles, onRemoveFile, onReindex }) {
  const [confirming, setConfirming] = useState(null)
  const files = documents?.files ?? []
  const indexing = Boolean(documents?.indexing)
  const progress = documents?.progress

  return (
    <section className="library" aria-labelledby="library-heading">
      <div className="library-head">
        <h2 className="sidebar-heading" id="library-heading">
          Library {files.length > 0 && <span className="count">{files.length}</span>}
        </h2>
        <button type="button" className="small-button" onClick={onAddFiles} disabled={!documents}>
          <UploadIcon size={15} /> Add files
        </button>
      </div>

      {!documents && <p className="sidebar-empty">Connecting to the backend…</p>}
      {documents && files.length === 0 && uploads.length === 0 && (
        <p className="sidebar-empty">Add PDFs, slides and notes to ask questions about them.</p>
      )}

      <ul className="file-list">
        {files.map((file) => {
          const note = fileNote(file, indexing)
          if (confirming === file.path) {
            return (
              <li key={file.path} className="file is-confirming">
                <span className="confirm-text">Remove {basename(file.path)} from your library?</span>
                <span className="confirm-actions">
                  <button
                    type="button"
                    className="small-button danger"
                    onClick={() => {
                      setConfirming(null)
                      onRemoveFile(file.path)
                    }}
                  >
                    Remove
                  </button>
                  <button type="button" className="small-button" onClick={() => setConfirming(null)}>
                    Cancel
                  </button>
                </span>
              </li>
            )
          }
          return (
            <li key={file.path} className="file" title={file.path}>
              <TypeBadge type={file.type} />
              <span className="file-text">
                <span className="file-name">{prettyName(file.path)}</span>
                <span className={`file-note${note.tone ? ` is-${note.tone}` : ''}`} title={note.title}>{note.text}</span>
              </span>
              <button
                type="button"
                className="icon-button file-remove"
                onClick={() => setConfirming(file.path)}
                aria-label={`Remove ${basename(file.path)} from your library`}
              >
                <TrashIcon size={15} />
              </button>
            </li>
          )
        })}
        {uploads.map((upload) => (
          <li key={upload.id} className="file is-uploading">
            <TypeBadge type={upload.type} />
            <span className="file-text">
              <span className="file-name">{prettyName(upload.name)}</span>
              <span className="progress is-small" role="progressbar" aria-label={`Uploading ${upload.name}`}
                aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(upload.progress * 100)}>
                <span style={{ width: `${Math.max(4, upload.progress * 100)}%` }} />
              </span>
            </span>
          </li>
        ))}
      </ul>

      {indexing && (
        <div className="index-progress" role="status">
          <span>
            {progress?.total
              ? `Indexing ${Math.min(progress.done + 1, progress.total)} of ${progress.total}${progress.current ? `: ${basename(progress.current)}` : ''}`
              : 'Checking for changes…'}
          </span>
          <span className="progress is-small">
            <span style={{ width: `${progress?.total ? Math.max(4, (progress.done / progress.total) * 100) : 8}%` }} />
          </span>
        </div>
      )}
      {documents?.error && !indexing && (
        <p className="library-error">
          Indexing failed: {documents.error}{' '}
          <button type="button" className="link-button" onClick={onReindex}>Try again</button>
        </p>
      )}
      {documents && !indexing && !documents.error && (
        <button type="button" className="link-button rescan" onClick={onReindex}
          title="Look for files added, changed or deleted in the data folder outside the app">
          <RefreshIcon size={14} /> Check the data folder for changes
        </button>
      )}
    </section>
  )
}

export default function Sidebar({
  open,
  inert,
  appName,
  mode,
  streaming,
  chats,
  activeId,
  documents,
  uploads,
  profileName,
  onClose,
  onCollapse,
  onNewChat,
  onSelectChat,
  onDeleteChat,
  onAddFiles,
  onRemoveFile,
  onReindex,
  onOpenMemory,
}) {
  return (
    <aside className={`sidebar${open ? ' is-open' : ''}`} aria-label="Chats and library" inert={inert}>
      <div className="sidebar-top">
        <div className="brand">
          <Orb mode={mode} size={26} active={streaming} still={!streaming} />
          <span className="brand-name">{appName}</span>
        </div>
        <button type="button" className="icon-button sidebar-collapse" onClick={onCollapse} aria-label="Hide sidebar" title="Hide sidebar">
          <PanelIcon />
        </button>
        <button type="button" className="icon-button sidebar-close" onClick={onClose} aria-label="Close sidebar">
          <CloseIcon />
        </button>
      </div>

      <button type="button" className="new-chat" onClick={onNewChat}>
        <PlusIcon size={17} /> New chat
      </button>

      <ChatList chats={chats} activeId={activeId} onSelectChat={onSelectChat} onDeleteChat={onDeleteChat} />

      <Library documents={documents} uploads={uploads} onAddFiles={onAddFiles} onRemoveFile={onRemoveFile} onReindex={onReindex} />

      <button type="button" className="memory-card" onClick={onOpenMemory}>
        <span className="avatar" aria-hidden="true">{profileName ? profileName[0].toUpperCase() : <UserIcon size={18} />}</span>
        <span className="memory-text">
          <span className="memory-title">{profileName || 'Memory'}</span>
          <span className="memory-sub">{profileName ? 'Edit memory' : 'Tell the assistant about you'}</span>
        </span>
      </button>
    </aside>
  )
}
