import { useState, useRef, useEffect } from 'react'
import axios from 'axios'
import './App.css'

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
// Must exceed the backend's OLLAMA_TIMEOUT (120 s by default) so the backend's own error can arrive.
const REQUEST_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS) || 150000

const describeError = (err) => {
  if (err.code === 'ECONNABORTED' || err.code === 'ETIMEDOUT') {
    return `No answer after ${REQUEST_TIMEOUT_MS / 1000} s. The model may be overloaded or too large; try again or use a smaller OLLAMA_MODEL.`
  }
  if (!err.response) {
    return `Can't reach the backend at ${API_BASE_URL}. Is it running?`
  }
  const detail = err.response.data?.detail
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg).join('; ') // FastAPI validation errors (422)
  }
  return detail || err.message
}

const basename = (path) => String(path).split(/[\\/]/).pop()

// One chip per file, listing the chunk numbers that were used from it.
const groupSources = (sources) => {
  const byFile = new Map()
  for (const source of sources) {
    const path = typeof source === 'string' ? source : source?.source_path || source?.filename || 'Unknown source'
    const name = basename(path)
    const entry = byFile.get(name) || { name, path, chunks: [] }
    if (source?.chunk_index !== undefined && !entry.chunks.includes(source.chunk_index)) {
      entry.chunks.push(source.chunk_index)
    }
    byFile.set(name, entry)
  }
  return [...byFile.values()]
}

function App() {
  const [messages, setMessages] = useState([])
  const [inputValue, setInputValue] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [theme, setTheme] = useState('light')
  const [mode, setMode] = useState('rag') // 'rag' or 'llm'
  const messagesEndRef = useRef(null)

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  const handleSend = async (e) => {
    if (e) e.preventDefault()
    if (!inputValue.trim() || isLoading) return

    const userMessage = inputValue.trim()
    setInputValue('')

    const newUserMessage = {
      id: Date.now(),
      role: 'user',
      content: userMessage,
      timestamp: new Date()
    }
    setMessages(prev => [...prev, newUserMessage])
    setIsLoading(true)

    try {
      const response = await axios.post(
        `${API_BASE_URL}/chat`,
        { query: userMessage, top_k: 3, mode },
        { timeout: REQUEST_TIMEOUT_MS }
      )

      console.log('chat response', response.data)

      const answerText = response.data.answer && response.data.answer.trim()
        ? response.data.answer
        : 'No answer was returned from the backend. Check the browser console for more details.'

      const assistantMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: answerText,
        sources: response.data.sources || [],
        usedDocuments: response.data.used_documents,
        timestamp: new Date()
      }

      setMessages(prev => [...prev, assistantMessage])
    } catch (err) {
      console.error('Error sending message:', err)
      const errorMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: `Error: ${describeError(err)}`,
        isError: true,
        timestamp: new Date()
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const handleClear = () => {
    setMessages([])
  }

  const toggleTheme = () => {
    setTheme(prev => (prev === 'light' ? 'dark' : 'light'))
    document.documentElement.setAttribute('data-theme', theme === 'light' ? 'dark' : 'light')
  }

  return (
    <div className={`app-container ${theme}`}>
      <div className="chat-header">
        <div className="title-group">
          <div>
            <h1>Personal AI Assistant</h1>
            <p className="subtitle">Ask about your docs or anything else</p>
          </div>
          <div className="header-actions">
            <div className="mode-toggle">
              <button
                type="button"
                className={`chip ${mode === 'rag' ? 'active' : ''}`}
                onClick={() => setMode('rag')}
                disabled={isLoading}
              >
                📚 RAG (use my docs)
              </button>
              <button
                type="button"
                className={`chip ${mode === 'llm' ? 'active' : ''}`}
                onClick={() => setMode('llm')}
                disabled={isLoading}
              >
                🤖 LLM only
              </button>
            </div>
            <button className="chip secondary" onClick={handleClear} disabled={isLoading || messages.length === 0}>
              Clear chat
            </button>
            <button className="chip" onClick={toggleTheme}>
              {theme === 'light' ? '☾ Dark' : '☀ Light'}
            </button>
            <span className={`status ${isLoading ? 'busy' : 'ready'}`}>
              {isLoading ? 'Thinking…' : 'Ready'}
            </span>
          </div>
        </div>
      </div>

      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="welcome-message">
            <p>👋 Welcome! Start a conversation by asking a question about your documents.</p>
            <p className="hint">Try: "What are my notes about system design?"</p>
          </div>
        )}

        {messages.map((message) => (
          <div key={message.id} className={`message ${message.role}`}>
            <div className="avatar">{message.role === 'user' ? '👤' : '🤖'}</div>
            <div className="message-content">
              <div className="message-header">
                <span className="message-role">
                  {message.role === 'user' ? 'You' : 'Assistant'}
                </span>
                <span className="message-time">
                  {message.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
                {message.usedDocuments === false && (
                  <span className="answer-badge" title="Not based on your documents">general knowledge</span>
                )}
              </div>
              <div className={`message-text ${message.isError ? 'error-text' : ''}`}>
                {message.content}
              </div>
              
              {message.role === 'assistant' && message.sources && message.sources.length > 0 && (
                <div className="sources-section">
                  <div className="sources-header">Sources</div>
                  <div className="sources-list">
                    {groupSources(message.sources).map((file) => (
                      <span key={file.name} className="source-chip" title={file.path}>
                        📄 {file.name}
                        {file.chunks.length > 0 && (
                          <span className="source-meta">
                            {' '}• {file.chunks.length === 1 ? 'chunk' : 'chunks'} {file.chunks.join(', ')}
                          </span>
                        )}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        ))}

        {isLoading && (
          <div className="message assistant">
            <div className="message-content">
              <div className="message-header">
                <span className="message-role">Assistant</span>
              </div>
              <div className="loading-indicator">
                <span className="loading-dot"></span>
                <span className="loading-dot"></span>
                <span className="loading-dot"></span>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      <form className="chat-input-form" onSubmit={handleSend}>
        <textarea
          className="chat-input"
          placeholder="Ask anything, or ask about your documents..."
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isLoading}
          rows={2}
        />
        <div className="input-actions">
          <span className="hint-text">Enter to send • Shift+Enter for new line</span>
          <button
            type="submit"
            className="send-button"
            disabled={!inputValue.trim() || isLoading}
          >
            {isLoading ? '⏳' : '➤'}
          </button>
        </div>
      </form>
    </div>
  )
}

export default App
