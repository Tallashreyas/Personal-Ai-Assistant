import { useEffect, useRef, useState } from 'react'

// Rendered only while open; a fresh draft of the profile is made each time it opens.
export default function MemoryDialog({ profile, chatCount, onSave, onClose, onDeleteAllChats }) {
  const dialogRef = useRef(null)
  const [name, setName] = useState(profile.name)
  const [about, setAbout] = useState(profile.about)

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  const save = (event) => {
    event.preventDefault()
    onSave({ name: name.trim(), about: about.trim() })
  }

  return (
    <dialog ref={dialogRef} className="memory-dialog" onClose={onClose} aria-labelledby="memory-heading">
      <form onSubmit={save}>
        <h2 id="memory-heading">Memory</h2>
        <p className="dialog-intro">
          The assistant uses this in every chat, in both modes. It is saved only in this browser.
          When you write “my name is …” in a chat, your name is saved here automatically.
        </p>

        <label className="field">
          <span>Your name</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoComplete="given-name" />
        </label>

        <label className="field">
          <span>About you</span>
          <textarea
            value={about}
            onChange={(e) => setAbout(e.target.value)}
            maxLength={500}
            rows={4}
            placeholder="For example: third-year Engineering Science student; I like short answers with an example."
          />
          <span className="field-help">{500 - about.length} characters left</span>
        </label>

        <div className="dialog-actions">
          <button
            type="button"
            className="danger-link"
            onClick={onDeleteAllChats}
            disabled={chatCount === 0}
          >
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
