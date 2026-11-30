import { useEffect, useRef, useState } from 'react'
import { CloseIcon, UserIcon } from '../icons.jsx'

const LENGTHS = [
  { id: 'concise', title: 'Concise', text: 'The key point' },
  { id: 'balanced', title: 'Balanced', text: 'Fits the question' },
  { id: 'detailed', title: 'Detailed', text: 'Steps and examples' },
]

// Rendered only while open; a fresh draft of the profile is made each time it opens.
export default function MemoryDialog({ profile, chatCount, onSave, onClose, onDeleteAllChats }) {
  const dialogRef = useRef(null)
  const [name, setName] = useState(profile.name)
  const [about, setAbout] = useState(profile.about)
  const [length, setLength] = useState(profile.length || 'balanced')

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  const save = (event) => {
    event.preventDefault()
    onSave({ name: name.trim(), about: about.trim(), length })
  }

  return (
    <dialog
      ref={dialogRef}
      className="memory-dialog"
      onClose={onClose}
      onClick={(e) => e.target === e.currentTarget && dialogRef.current?.close()} // a click on the backdrop
      aria-labelledby="memory-heading"
    >
      <form onSubmit={save}>
        <header className="dialog-head">
          <span className="avatar is-large" aria-hidden="true">{name.trim() ? name.trim()[0].toUpperCase() : <UserIcon size={24} />}</span>
          <div>
            <h2 id="memory-heading">Memory</h2>
            <p className="dialog-intro">Used in every chat, in both modes. Saved only in this browser.</p>
          </div>
          <button type="button" className="icon-button dialog-close" onClick={() => dialogRef.current?.close()} aria-label="Close">
            <CloseIcon />
          </button>
        </header>

        <label className="field">
          <span>Your name</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoComplete="given-name" />
          <span className="field-help">Saying “my name is …” in a chat fills this in for you.</span>
        </label>

        <label className="field">
          <span>About you</span>
          <textarea
            value={about}
            onChange={(e) => setAbout(e.target.value)}
            maxLength={500}
            rows={4}
            placeholder="For example: third-year engineering student; I like short answers with an example."
          />
          <span className="field-help">{500 - about.length} characters left</span>
        </label>

        <fieldset className="field length-field">
          <legend>Answer length</legend>
          <div className="length-options">
            {LENGTHS.map((option) => (
              <label key={option.id} className={`length-option${length === option.id ? ' is-checked' : ''}`}>
                <input
                  type="radio"
                  name="answer-length"
                  value={option.id}
                  checked={length === option.id}
                  onChange={() => setLength(option.id)}
                />
                <span className="length-title">{option.title}</span>
                <span className="length-text">{option.text}</span>
              </label>
            ))}
          </div>
          <span className="field-help">Asking for detail in a message (“explain in detail”, “elaborate”) always gets a detailed answer.</span>
        </fieldset>

        <div className="dialog-actions">
          <button type="button" className="danger-link" onClick={onDeleteAllChats} disabled={chatCount === 0}>
            Delete all chats
          </button>
          <span className="dialog-spacer" />
          <button type="button" className="quiet-button" onClick={() => dialogRef.current?.close()}>
            Cancel
          </button>
          <button type="submit" className="primary-button">Save</button>
        </div>
      </form>
    </dialog>
  )
}
