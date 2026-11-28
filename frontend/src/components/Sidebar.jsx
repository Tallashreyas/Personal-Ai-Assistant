import { basename } from '../chat.js'
import { CloseIcon, FileIcon, MemoryIcon, NibIcon, PlusIcon, RefreshIcon, TrashIcon } from '../icons.jsx'

export default function Sidebar({
  open,
  chats,
  activeId,
  documents,
  memoryName,
  onClose,
  onNewChat,
  onSelectChat,
  onDeleteChat,
  onReindex,
  onOpenMemory,
}) {
  const files = documents?.files ?? []
  const indexing = Boolean(documents?.indexing)

  return (
    <aside className={`sidebar${open ? ' is-open' : ''}`} aria-label="Chats and documents">
      <div className="sidebar-top">
        <div className="brand">
          <span className="brand-mark"><NibIcon size={20} /></span>
          <span className="brand-name">Personal AI Assistant</span>
        </div>
        <button type="button" className="icon-button sidebar-close" onClick={onClose} aria-label="Close sidebar">
          <CloseIcon />
        </button>
      </div>

      <button type="button" className="new-chat" onClick={onNewChat}>
        <PlusIcon size={17} /> New chat
      </button>

      <nav className="chat-list" aria-label="Your chats">
        <h2 className="sidebar-heading">Chats</h2>
        {chats.length === 0 ? (
          <p className="sidebar-empty">Your conversations will be listed here.</p>
        ) : (
          <ul>
            {chats.map((chat) => (
              <li key={chat.id} className={chat.id === activeId ? 'is-active' : undefined}>
                <button
                  type="button"
                  className="chat-link"
                  onClick={() => onSelectChat(chat.id)}
                  aria-current={chat.id === activeId ? 'page' : undefined}
                >
                  {chat.title}
                </button>
                <button
                  type="button"
                  className="icon-button chat-delete"
                  onClick={() => onDeleteChat(chat.id)}
                  aria-label={`Delete chat: ${chat.title}`}
                >
                  <TrashIcon size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>

      <section className="library" aria-labelledby="library-heading">
        <h2 className="sidebar-heading" id="library-heading">Your documents</h2>
        {files.length === 0 ? (
          <p className="sidebar-empty">
            Nothing indexed yet. Put PDFs in <code>data/pdfs</code> and notes in <code>data/notes</code>, then re-index.
          </p>
        ) : (
          <ul className="file-list">
            {files.map((file) => (
              <li key={file.path} title={file.path}>
                <FileIcon type={file.type} size={16} />
                <span className="file-name">{basename(file.path)}</span>
              </li>
            ))}
          </ul>
        )}
        {documents?.error && !indexing && <p className="library-error">Re-index failed: {documents.error}</p>}
        <button type="button" className="quiet-button" onClick={onReindex} disabled={indexing || !documents}>
          <RefreshIcon size={16} className={indexing ? 'spin' : undefined} />
          {indexing ? 'Re-indexing…' : 'Re-index documents'}
        </button>
      </section>

      <button type="button" className="memory-button" onClick={onOpenMemory}>
        <MemoryIcon size={18} />
        <span>
          <span className="memory-title">Memory</span>
          <span className="memory-sub">{memoryName ? `Knows you as ${memoryName}` : 'Tell the assistant about you'}</span>
        </span>
      </button>
    </aside>
  )
}
