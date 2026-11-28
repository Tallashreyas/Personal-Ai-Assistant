// Pure helpers for chats and messages (no React).

export const MAX_HISTORY_MESSAGES = 200 // sent to the backend, which keeps the most recent part that fits

export const uid = () =>
  globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`

export const basename = (path) => String(path).split(/[\\/]/).pop()

/** "pdfs/Multivariable___Lecture_7.pdf" -> "Multivariable Lecture 7" */
export const prettyName = (path) =>
  basename(path).replace(/\.[^.]+$/, '').replace(/[_\s]+/g, ' ').trim()

export const titleFrom = (text) => {
  const title = text.replace(/\s+/g, ' ').trim()
  return title.length > 60 ? `${title.slice(0, 57)}…` : title
}

/**
 * The conversation so far, as the backend expects it: complete question/answer pairs only.
 * A question whose answer failed (or is still being written) is left out.
 */
export function buildHistory(messages) {
  const turns = []
  for (let i = 0; i < messages.length; i += 1) {
    const question = messages[i]
    const answer = messages[i + 1]
    if (question.role !== 'user' || answer?.role !== 'assistant') continue
    if (!answer.content?.trim() || answer.status === 'error' || answer.status === 'streaming') continue
    turns.push(
      { role: 'user', content: question.content.slice(0, 20000) },
      { role: 'assistant', content: answer.content.slice(0, 20000), used_documents: Boolean(answer.usedDocuments) },
    )
  }
  return turns.slice(-MAX_HISTORY_MESSAGES)
}

/** One entry per file, with the (1-based) parts of it that were used. */
export function groupSources(sources = []) {
  const byFile = new Map()
  for (const source of sources) {
    const path = source?.source_path || 'Unknown file'
    const entry = byFile.get(path) || { path, name: basename(path), type: source?.source_type, parts: [] }
    if (Number.isInteger(source?.chunk_index) && !entry.parts.includes(source.chunk_index + 1)) {
      entry.parts.push(source.chunk_index + 1)
    }
    byFile.set(path, entry)
  }
  return [...byFile.values()].map((entry) => ({ ...entry, parts: entry.parts.sort((a, b) => a - b) }))
}

/** Saved chats from an older or damaged localStorage value, cleaned up. */
export function restoreChats(saved) {
  if (!Array.isArray(saved)) return []
  return saved
    .filter((chat) => chat && typeof chat.id === 'string' && Array.isArray(chat.messages))
    .map((chat) => ({
      ...chat,
      // An answer that was still being written when the page closed is kept as stopped.
      messages: chat.messages.map((m) => (m.status === 'streaming' ? { ...m, status: 'stopped' } : m)),
    }))
}

export function documentSuggestions(files) {
  const suggestions = files.slice(0, 2).map((file) => `Summarize ${prettyName(file.path)}`)
  suggestions.push('What topics do my documents cover?')
  const pdf = files.find((file) => file.type === 'pdf')
  if (pdf) suggestions.push(`Quiz me with three questions on ${prettyName(pdf.path)}`)
  return [...new Set(suggestions)].slice(0, 4)
}

export const GENERAL_SUGGESTIONS = [
  'Explain recursion with a simple example',
  'Plan a one-week revision schedule for my exams',
  'Write a Python function that checks for palindromes',
  'How should I prepare for a project viva?',
]
