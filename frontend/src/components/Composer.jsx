import { useEffect, useRef, useState } from 'react'
import { NibIcon, PencilIcon, SendIcon, StopIcon } from '../icons.jsx'

const MODES = [
  {
    id: 'rag',
    label: 'My documents',
    Icon: NibIcon,
    placeholder: 'Ask about your notes and PDFs…',
    hint: 'Answers come from your indexed notes and PDFs, with sources.',
  },
  {
    id: 'llm',
    label: 'General',
    Icon: PencilIcon,
    placeholder: 'Ask anything…',
    hint: "Answers come from the model's general knowledge.",
  },
]

export default function Composer({ mode, onModeChange, onSend, onStop, streaming, focusKey }) {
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
    <form className={`composer composer-${mode}`} onSubmit={submit}>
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
        <div className="mode-switch" role="radiogroup" aria-label="Answer from">
          {MODES.map((option) => (
            <button
              key={option.id}
              type="button"
              role="radio"
              aria-checked={mode === option.id}
              className={`mode-option mode-${option.id}`}
              onClick={() => onModeChange(option.id)}
            >
              <option.Icon size={16} />
              {option.label}
            </button>
          ))}
        </div>
        <p className="composer-hint">{current.hint}</p>
        {streaming ? (
          <button type="button" className="send-button is-stop" onClick={onStop} aria-label="Stop answering">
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
