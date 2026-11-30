import { useEffect, useRef, useState } from 'react'
import { BookIcon, GlobeIcon, PaperclipIcon, SendIcon, StopIcon } from '../icons.jsx'

const MODES = [
  {
    id: 'rag',
    label: 'My documents',
    Icon: BookIcon,
    placeholder: 'Ask about your notes and slides…',
    hint: 'Answers from your library, with the pages they come from',
  },
  {
    id: 'llm',
    label: 'General',
    Icon: GlobeIcon,
    placeholder: 'Ask anything…',
    hint: "Answers from the model's general knowledge",
  },
]

function ModeSwitch({ mode, onChange }) {
  const buttons = useRef({})
  const move = (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return
    event.preventDefault()
    const next = mode === 'rag' ? 'llm' : 'rag'
    onChange(next)
    buttons.current[next]?.focus()
  }
  return (
    <div className="mode-switch" role="radiogroup" aria-label="Answer from" data-mode={mode} onKeyDown={move}>
      <span className="mode-thumb" aria-hidden="true" />
      {MODES.map((option) => (
        <button
          key={option.id}
          ref={(el) => {
            buttons.current[option.id] = el
          }}
          type="button"
          role="radio"
          aria-checked={mode === option.id}
          tabIndex={mode === option.id ? 0 : -1}
          className="mode-option"
          onClick={() => onChange(option.id)}
        >
          <option.Icon size={16} />
          <span>{option.label}</span>
        </button>
      ))}
    </div>
  )
}

export default function Composer({ mode, onModeChange, onSend, onStop, onAttach, streaming, focusKey }) {
  const [text, setText] = useState('')
  const textareaRef = useRef(null)
  const current = MODES.find((m) => m.id === mode) ?? MODES[0]

  useEffect(() => {
    textareaRef.current?.focus()
  }, [focusKey])

  const resize = (el) => {
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }

  const submit = (event) => {
    event?.preventDefault()
    if (streaming || !text.trim()) return
    if (onSend(text)) {
      setText('')
      if (textareaRef.current) textareaRef.current.style.height = 'auto'
    }
  }

  return (
    <form className="composer" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="message">Message</label>
      <textarea
        id="message"
        ref={textareaRef}
        className="composer-input"
        rows={1}
        value={text}
        placeholder={current.placeholder}
        maxLength={8000}
        onChange={(e) => {
          setText(e.target.value)
          resize(e.target)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
        }}
      />
      <div className="composer-bar">
        <button
          type="button"
          className="icon-button attach-button"
          onClick={onAttach}
          aria-label="Add files to your library"
          title="Add files to your library (PDF, PowerPoint, Word, text, Markdown)"
        >
          <PaperclipIcon />
        </button>
        <ModeSwitch mode={mode} onChange={onModeChange} />
        <p className="composer-hint">{current.hint}</p>
        {streaming ? (
          <button type="button" className="send-button is-stop" onClick={onStop} aria-label="Stop answering" title="Stop (Esc)">
            <StopIcon />
          </button>
        ) : (
          <button type="submit" className="send-button" disabled={!text.trim()} aria-label="Send message">
            <SendIcon />
          </button>
        )}
      </div>
    </form>
  )
}
