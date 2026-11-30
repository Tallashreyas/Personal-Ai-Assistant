// Pure helpers for chats, messages and the library (no React).

export const MAX_HISTORY_MESSAGES = 200 // sent to the backend, which keeps the most recent part that fits

export const UPLOADABLE = /\.(pdf|pptx|docx|txt|md)$/i
export const UPLOAD_ACCEPT = '.pdf,.pptx,.docx,.txt,.md'

export const uid = () =>
  globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`

export const basename = (path) => String(path).split(/[\\/]/).pop()

export const extension = (path) => (basename(path).match(/\.([^.]+)$/)?.[1] ?? '').toLowerCase()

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

/** "p. 3", "slide 3" or "part 2": where in its file a passage came from. */
export function placeOf(source) {
  if (Number.isInteger(source?.page)) return `${extension(source.source_path) === 'pptx' ? 'slide' : 'p.'} ${source.page}`
  return Number.isInteger(source?.chunk_index) ? `part ${source.chunk_index + 1}` : ''
}

/** One entry per file, with where each passage came from and its text, in reading order. */
export function groupSources(sources = []) {
  const byFile = new Map()
  for (const source of sources) {
    const path = source?.source_path || 'Unknown file'
    const entry = byFile.get(path) || { path, name: basename(path), type: extension(path), passages: [] }
    entry.passages.push({ place: placeOf(source), order: source?.page ?? source?.chunk_index ?? 0, excerpt: source?.excerpt ?? '' })
    byFile.set(path, entry)
  }
  return [...byFile.values()].map((entry) => {
    const passages = entry.passages.sort((a, b) => a.order - b.order)
    return { ...entry, passages, places: [...new Set(passages.map((p) => p.place).filter(Boolean))] }
  })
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

/** Chats matching `query` (title or any message), grouped as Today / Yesterday / Previous 7 days / Older. */
export function groupChats(chats, query, now) {
  const needle = query.trim().toLowerCase()
  const matches = needle
    ? chats.filter((c) => c.title.toLowerCase().includes(needle) || c.messages.some((m) => m.content?.toLowerCase().includes(needle)))
    : chats
  const startOfToday = new Date(now).setHours(0, 0, 0, 0)
  const day = 24 * 60 * 60 * 1000
  const groups = [
    { label: 'Today', after: startOfToday },
    { label: 'Yesterday', after: startOfToday - day },
    { label: 'Previous 7 days', after: startOfToday - 7 * day },
    { label: 'Older', after: -Infinity },
  ].map((group) => ({ ...group, chats: [] }))
  for (const chat of matches) {
    const time = chat.updatedAt ?? chat.createdAt ?? 0
    groups.find((group) => time >= group.after).chats.push(chat)
  }
  return groups.filter((group) => group.chats.length)
}

/** The chat as a Markdown document, for "Download chat". */
export function chatToMarkdown(chat, assistantName = 'Assistant') {
  const lines = [`# ${chat.title}`, '']
  for (const message of chat.messages) {
    if (message.role === 'user') {
      lines.push(`**You:** ${message.content}`, '')
    } else if (message.content) {
      const origin = message.usedDocuments ? 'from your documents' : 'general knowledge'
      lines.push(`**${assistantName}** (${origin}):`, '', message.content, '')
      const files = groupSources(message.sources)
      if (files.length) lines.push(`Sources: ${files.map((f) => [f.name, ...f.places].join(', ')).join('; ')}`, '')
    }
  }
  return lines.join('\n')
}

export const fileSlug = (title) => title.replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').slice(0, 60) || 'chat'

const OVERVIEW = {
  kind: 'overview',
  title: 'Overview',
  text: 'What topics do my documents cover?',
  prompt: 'What topics do my documents cover?',
}

/** Four starting points built from the indexed files: summary, quiz, key terms and an overview. */
export function documentSuggestions(files) {
  const indexed = files.filter((file) => file.chunks > 0)
  if (!indexed.length) return [OVERVIEW]
  const first = indexed[0]
  const slides = indexed.find((file) => ['pdf', 'pptx'].includes(file.type)) ?? first
  const other = indexed.find((file) => file !== slides) ?? first
  const name = (file) => prettyName(file.path)
  return [
    { kind: 'summary', title: 'Summarize', text: name(first), prompt: `Summarize ${name(first)}` },
    {
      kind: 'quiz',
      title: 'Quiz me',
      text: `Three questions on ${name(slides)}`,
      prompt: `Quiz me with three questions on ${name(slides)}`,
    },
    {
      kind: 'terms',
      title: 'Key terms',
      text: `The main terms in ${name(other)}`,
      prompt: `List the key terms in ${name(other)} with a one-line definition each`,
    },
    OVERVIEW,
  ]
}

export const GENERAL_SUGGESTIONS = [
  { kind: 'explain', title: 'Explain', text: 'Recursion, with a simple example', prompt: 'Explain recursion with a simple example' },
  { kind: 'plan', title: 'Plan', text: 'A one-week revision schedule for my exams', prompt: 'Plan a one-week revision schedule for my exams' },
  { kind: 'code', title: 'Code', text: 'A Python function that checks for palindromes', prompt: 'Write a Python function that checks for palindromes' },
  { kind: 'prepare', title: 'Prepare', text: 'How to get ready for a project viva', prompt: 'How should I prepare for a project viva?' },
]
