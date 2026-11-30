import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')
// A streamed answer is abandoned if no data arrives for this long. Keep it above the backend's
// OLLAMA_TIMEOUT (120 s by default) so the backend's own, more specific error arrives first.
export const IDLE_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS) || 150000

const http = axios.create({ baseURL: API_BASE_URL, timeout: 15000 })

export const getStatus = () => http.get('/status').then((response) => response.data)
export const warmUp = () => http.post('/warmup').then((response) => response.data)
export const reindexDocuments = () => http.post('/documents/reindex').then((response) => response.data)

const readableError = (error) => {
  if (!error.response) return new Error(OFFLINE_MESSAGE)
  return new Error(detailOf(error.response.data) || `The backend answered with HTTP ${error.response.status}.`)
}

/** Add a file to the library; the backend indexes it. onProgress(fraction) follows the upload. */
export const uploadDocument = (file, onProgress) =>
  http
    .post('/documents', file, {
      params: { name: file.name },
      headers: { 'Content-Type': 'application/octet-stream' },
      timeout: 0,
      onUploadProgress: (event) => event.total && onProgress?.(event.loaded / event.total),
    })
    .then((response) => response.data)
    .catch((error) => Promise.reject(readableError(error)))

/** Take a file out of the library (the backend moves it to data/removed). */
export const removeDocument = (path) =>
  http
    .delete('/documents', { params: { path } })
    .then((response) => response.data)
    .catch((error) => Promise.reject(readableError(error)))

const OFFLINE_MESSAGE =
  `Can't reach the assistant's backend at ${API_BASE_URL}. Start it from the backend folder with: ` +
  'python -m uvicorn main:app --host 127.0.0.1 --port 8000'

function detailOf(body) {
  const detail = body?.detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ') // FastAPI validation errors (422)
  return typeof detail === 'string' ? detail : null
}

/**
 * POST /chat/stream and hand the answer over while it is written.
 * onMeta({mode, used_documents, sources}) comes first, then onToken(text) for each piece.
 * Resolves when the answer is complete; rejects with an Error whose message is shown to the user,
 * or with an AbortError when `signal` is aborted (the Stop button).
 */
export async function streamChat(payload, { signal, onMeta, onToken }) {
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal?.addEventListener('abort', abort)

  let idleTimer
  let timedOut = false
  const resetIdleTimer = () => {
    clearTimeout(idleTimer)
    idleTimer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, IDLE_TIMEOUT_MS)
  }
  const failure = (err) => {
    if (timedOut) {
      return new Error(
        `No answer for ${Math.round(IDLE_TIMEOUT_MS / 1000)} s. The model may be too slow for this computer; ` +
          'try again, or set a smaller OLLAMA_MODEL.',
      )
    }
    if (signal?.aborted) return err
    return err instanceof TypeError ? new Error(OFFLINE_MESSAGE) : err
  }

  resetIdleTimer()
  try {
    let response
    try {
      response = await fetch(`${API_BASE_URL}/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      })
    } catch (err) {
      throw failure(err)
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      throw new Error(detailOf(body) || `The backend answered with HTTP ${response.status}.`)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    for (;;) {
      let chunk
      try {
        chunk = await reader.read()
      } catch (err) {
        throw failure(err)
      }
      if (chunk.done) break
      resetIdleTimer()
      buffer += decoder.decode(chunk.value, { stream: true })
      let newline
      while ((newline = buffer.indexOf('\n')) !== -1) {
        const line = buffer.slice(0, newline).trim()
        buffer = buffer.slice(newline + 1)
        if (!line) continue
        const event = JSON.parse(line)
        if (event.type === 'meta') onMeta?.(event)
        else if (event.type === 'token') onToken?.(event.text)
        else if (event.type === 'error') throw new Error(event.detail)
        else if (event.type === 'done') {
          reader.cancel().catch(() => {})
          return
        }
      }
    }
    throw new Error('The answer stopped before it was finished. Check the backend window for errors.')
  } finally {
    clearTimeout(idleTimer)
    signal?.removeEventListener('abort', abort)
  }
}
