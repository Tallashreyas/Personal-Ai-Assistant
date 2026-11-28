import { memo, useState } from 'react'
import Markdown from '../Markdown.jsx'
import { GENERAL_SUGGESTIONS, documentSuggestions, groupSources } from '../chat.js'
import { CheckIcon, CopyIcon, FileIcon, NibIcon, PencilIcon, RefreshIcon } from '../icons.jsx'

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
  if (!message.usedDocuments) return 'Nothing relevant in your documents. Thinking…'
  const files = groupSources(message.sources)
  return `Reading ${files.map((f) => f.name).join(', ')}…`
}

export const AssistantMessage = memo(function AssistantMessage({ message, onRetry }) {
  const [copied, setCopied] = useState(false)
  const streaming = message.status === 'streaming'
  const waiting = streaming && !message.content
  const fromDocuments = Boolean(message.usedDocuments)
  const known = message.usedDocuments != null || message.mode === 'llm'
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
      className={`answer ${fromDocuments ? 'answer-documents' : 'answer-general'}${streaming ? ' is-streaming' : ''}`}
      aria-busy={streaming}
    >
      {known && (
        <p className="answer-label">
          {fromDocuments ? <NibIcon size={15} /> : <PencilIcon size={15} />}
          {fromDocuments ? 'From your documents' : 'General knowledge'}
        </p>
      )}

      {waiting ? (
        <p className="answer-waiting">{waitingText(message)}</p>
      ) : (
        message.content && <Markdown text={message.content} />
      )}

      {message.status === 'stopped' && <p className="answer-note">Stopped before the answer was finished.</p>}

      {message.status === 'error' && (
        <div className="answer-error" role="alert">
          <Markdown text={message.error} />
          <button type="button" className="quiet-button" onClick={() => onRetry(message.id)}>
            <RefreshIcon size={15} /> Try again
          </button>
        </div>
      )}

      {files.length > 0 && (
        <div className="sources">
          <span className="sources-title">Sources</span>
          <ul>
            {files.map((file) => (
              <li key={file.path} title={file.path}>
                <FileIcon type={file.type} size={14} />
                {file.name}
                {file.parts.length > 0 && (
                  <span className="source-parts">
                    {file.parts.length === 1 ? 'part' : 'parts'} {file.parts.join(', ')}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {!streaming && message.content && message.status !== 'error' && (
        <div className="answer-actions">
          <button type="button" className="icon-button" onClick={copy} aria-label={copied ? 'Copied' : 'Copy answer'}>
            {copied ? <CheckIcon size={16} /> : <CopyIcon size={16} />}
          </button>
        </div>
      )}
    </article>
  )
})

function greeting(hour, name) {
  const part = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  return name ? `${part}, ${name}` : part
}

export function Welcome({ mode, hour, name, documents, onPick, onReindex }) {
  const files = documents?.files ?? []
  const indexing = Boolean(documents?.indexing)
  const suggestions = mode === 'rag' ? documentSuggestions(files) : GENERAL_SUGGESTIONS
  const noDocuments = mode === 'rag' && documents && files.length === 0

  return (
    <section className="welcome">
      <h2 className="welcome-title">{greeting(hour, name)}</h2>
      <p className="welcome-sub">
        {mode === 'rag'
          ? 'Ask about your notes and lecture PDFs. Answers list the files they come from.'
          : 'Ask anything. The assistant remembers what you tell it in this chat.'}
      </p>

      {noDocuments ? (
        <div className="welcome-empty">
          <p>
            No documents are indexed yet. Put PDFs in <code>data/pdfs</code> and notes in <code>data/notes</code>,
            then re-index them.
          </p>
          <button type="button" className="quiet-button" onClick={onReindex} disabled={indexing}>
            <RefreshIcon size={16} className={indexing ? 'spin' : undefined} />
            {indexing ? 'Re-indexing…' : 'Re-index documents'}
          </button>
        </div>
      ) : (
        <ul className="suggestions" aria-label="Suggestions">
          {suggestions.map((text) => (
            <li key={text}>
              <button type="button" onClick={() => onPick(text)}>
                {mode === 'rag' ? <NibIcon size={16} /> : <PencilIcon size={16} />}
                <span>{text}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
