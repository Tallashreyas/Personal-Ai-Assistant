import { memo, useState } from 'react'
import Markdown from '../Markdown.jsx'
import { GENERAL_SUGGESTIONS, basename, documentSuggestions, groupSources } from '../chat.js'
import { BookIcon, CheckIcon, CopyIcon, GlobeIcon, RefreshIcon, SuggestionIcon, UploadIcon } from '../icons.jsx'
import Orb from './Orb.jsx'
import TypeBadge from './TypeBadge.jsx'

export const UserMessage = memo(function UserMessage({ message }) {
  return (
    <div className="ask">
      <p className="ask-bubble">{message.content}</p>
    </div>
  )
})

function waitingText(message) {
  if (message.mode !== 'rag') return 'Thinking…'
  if (message.usedDocuments == null) return 'Searching your documents…'
  if (!message.usedDocuments) return 'Nothing on this in your documents. Thinking…'
  const files = groupSources(message.sources)
  return `Reading ${files.map((f) => f.name).join(', ')}…`
}

function Sources({ files, answerId }) {
  const [open, setOpen] = useState(null)
  const shown = files.find((file) => file.path === open)
  const panelId = `${answerId}-passages`
  return (
    <div className="sources">
      <p className="sources-title">Sources</p>
      <ul className="source-list">
        {files.map((file) => (
          <li key={file.path}>
            <button
              type="button"
              className={`source-chip${open === file.path ? ' is-open' : ''}`}
              aria-expanded={open === file.path}
              aria-controls={open === file.path ? panelId : undefined}
              title={`${file.path}: show the passages the answer used`}
              onClick={() => setOpen(open === file.path ? null : file.path)}
            >
              <TypeBadge type={file.type} />
              <span className="source-name">{file.name}</span>
              {file.places.length > 0 && <span className="source-places">{file.places.join(', ')}</span>}
            </button>
          </li>
        ))}
      </ul>
      {shown && (
        <div className="passages" id={panelId}>
          {shown.passages.map((passage, i) => (
            <figure className="passage" key={`${passage.place}-${i}`}>
              <figcaption>{passage.place || shown.name}</figcaption>
              <blockquote>{passage.excerpt || 'No preview for this passage.'}</blockquote>
            </figure>
          ))}
        </div>
      )}
    </div>
  )
}

export const AssistantMessage = memo(function AssistantMessage({ message, onRetry, onRegenerate }) {
  const [copied, setCopied] = useState(false)
  const streaming = message.status === 'streaming'
  const waiting = streaming && !message.content
  const fromDocuments = Boolean(message.usedDocuments)
  const known = message.usedDocuments != null || message.mode === 'llm'
  const tone = known ? (fromDocuments ? 'rag' : 'llm') : message.mode
  const files = groupSources(message.sources)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // Clipboard access can be blocked; the text can still be selected by hand.
    }
  }

  return (
    <article
      className={`answer ${tone === 'rag' ? 'tone-docs' : 'tone-general'}${streaming ? ' is-streaming' : ''}`}
      aria-busy={streaming}
    >
      <Orb mode={tone} size={30} active={streaming} still={!streaming} className="answer-avatar" />
      <div className="answer-body">
        <p className="answer-origin">
          {known ? (
            <span className="origin-chip">
              {fromDocuments ? <BookIcon size={14} /> : <GlobeIcon size={14} />}
              {fromDocuments ? 'From your documents' : 'General knowledge'}
            </span>
          ) : (
            <span className="origin-chip is-pending">Assistant</span>
          )}
        </p>

        {waiting ? (
          <p className="answer-waiting">{waitingText(message)}</p>
        ) : (
          message.content && <Markdown text={message.content} />
        )}

        {message.status === 'stopped' && <p className="answer-note">Stopped before the answer was finished.</p>}

        {message.status === 'error' && (
          <div className="answer-error" role="alert">
            <Markdown text={message.error} />
            {onRetry && (
              <button type="button" className="quiet-button" onClick={() => onRetry(message.id)}>
                <RefreshIcon size={15} /> Try again
              </button>
            )}
          </div>
        )}

        {files.length > 0 && <Sources files={files} answerId={message.id} />}

        {!streaming && message.content && message.status !== 'error' && (
          <div className={`answer-actions${onRegenerate ? ' is-latest' : ''}`}>
            <button type="button" className="icon-button" onClick={copy} aria-label={copied ? 'Copied' : 'Copy answer'} title="Copy">
              {copied ? <CheckIcon size={16} /> : <CopyIcon size={16} />}
            </button>
            {onRegenerate && (
              <button
                type="button"
                className="icon-button"
                onClick={() => onRegenerate(message.id)}
                aria-label="Regenerate answer"
                title="Regenerate"
              >
                <RefreshIcon size={16} />
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  )
})

function greeting(hour, name) {
  const part = hour < 5 ? 'Working late' : hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  return name ? `${part}, ${name}` : part
}

function LibraryState({ documents, uploading, onAddFiles, onReindex }) {
  const files = documents.files ?? []
  const progress = documents.progress
  const addButton = (
    <button type="button" className="primary-button" onClick={onAddFiles} disabled={uploading}>
      <UploadIcon size={17} /> {uploading ? 'Adding…' : 'Add files'}
    </button>
  )
  if (files.length === 0) {
    return (
      <div className="library-empty">
        <p className="library-empty-title">Your library is empty</p>
        <p>Add lecture slides, PDFs and notes, and ask about them here. Answers point to the page they come from.</p>
        {addButton}
        <p className="library-empty-hint">Or drop files anywhere on this window. PDF, PowerPoint, Word, text and Markdown.</p>
      </div>
    )
  }
  if (documents.indexing) {
    const share = progress?.total ? progress.done / progress.total : 0
    return (
      <div className="library-empty">
        <p className="library-empty-title">Reading your files</p>
        <p>
          {progress?.total
            ? `${progress.done} of ${progress.total} done${progress.current ? `, now ${basename(progress.current)}` : ''}.`
            : 'Getting ready…'}{' '}
          Suggestions appear here when it's finished.
        </p>
        <div className="progress" role="progressbar" aria-label="Indexing" aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={Math.round(share * 100)}>
          <span style={{ width: `${Math.max(4, share * 100)}%` }} />
        </div>
      </div>
    )
  }
  if (files.every((file) => file.no_text || file.error)) {
    return (
      <div className="library-empty">
        <p className="library-empty-title">Nothing to search in these files</p>
        <p>
          {files.length === 1 ? 'Your file has' : 'Your files have'} no text that can be read. Scanned PDFs need OCR
          first. Try a PDF with selectable text, slides or notes.
        </p>
        {addButton}
      </div>
    )
  }
  return (
    <div className="library-empty">
      <p className="library-empty-title">Your files aren't indexed yet</p>
      <p>Index them to ask questions about them. Only new and changed files are read.</p>
      <button type="button" className="primary-button" onClick={onReindex}>
        <RefreshIcon size={17} /> Index my files
      </button>
    </div>
  )
}

export function Welcome({ mode, hour, name, documents, uploading, onPick, onAddFiles, onReindex }) {
  const files = documents?.files ?? []
  const indexed = files.some((file) => file.chunks > 0)
  const suggestions = mode === 'rag' ? documentSuggestions(files) : GENERAL_SUGGESTIONS
  const showLibrary = mode === 'rag' && documents && !indexed

  return (
    <section className="welcome">
      <Orb mode={mode} size={88} className="welcome-orb" />
      <h2 className="welcome-title">{greeting(hour, name)}</h2>
      <p className="welcome-sub">
        {mode === 'rag'
          ? 'Ask about your lecture notes and slides. Every answer shows the pages it used.'
          : "Ask me anything. I'll remember what you tell me as we talk."}
      </p>

      {showLibrary ? (
        <LibraryState documents={documents} uploading={uploading} onAddFiles={onAddFiles} onReindex={onReindex} />
      ) : (
        <ul className="suggestions" aria-label="Suggestions">
          {suggestions.map((s) => (
            <li key={s.prompt}>
              <button type="button" className="suggestion" onClick={() => onPick(s.prompt)}>
                <span className="suggestion-icon">
                  <SuggestionIcon kind={s.kind} size={18} />
                </span>
                <span className="suggestion-title">{s.title}</span>
                <span className="suggestion-text">{s.text}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
