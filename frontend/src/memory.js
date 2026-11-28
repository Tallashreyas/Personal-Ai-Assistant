// Small helpers for what the app remembers in this browser.

export function load(key, fallback) {
  try {
    const raw = localStorage.getItem(key)
    return raw == null ? fallback : JSON.parse(raw)
  } catch {
    return fallback // private window, blocked storage or a damaged value
  }
}

export function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false // storage full or blocked: the app keeps working without it
  }
}

const NAME_INTRO = /\b(?:my name is|my name's|call me|i go by)\s+(.+)/i
// Words that end a name ("my name is Shreyas and I ...") or show it isn't one ("my name is not ...").
const NOT_A_NAME =
  /^(and|but|so|or|i|i'm|im|from|here|btw|by|who|what|how|please|not|a|an|the|just|also|actually|really|very|too|in|on|at|of|for|to|with|is|was|spelled|written|listed|mentioned)$/i

/** "my name is shreyas, what's yours?" -> "Shreyas". Null when the message doesn't introduce a name. */
export function detectName(message) {
  if (!message || message.length > 300) return null
  const match = message.match(NAME_INTRO)
  if (!match) return null
  const words = []
  for (const raw of match[1].split(/\s+/)) {
    const word = raw.replace(/[.,!?;:)"']+$/, '')
    if (!word || NOT_A_NAME.test(word) || !/^[\p{L}][\p{L}'-]*$/u.test(word)) break
    words.push(word === word.toLowerCase() ? word[0].toUpperCase() + word.slice(1) : word)
    if (word !== raw || words.length === 3) break // punctuation ends the name
  }
  return words.length ? words.join(' ') : null
}
