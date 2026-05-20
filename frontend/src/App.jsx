import { useState, useRef, useEffect } from 'react'
import axios from 'axios'
import './App.css'

const API_BASE_URL = 'http://localhost:8000'

function App() {
  const [messages, setMessages] = useState([])
  const [inputValue, setInputValue] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState(null)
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
    setError(null)

    const newUserMessage = {
      id: Date.now(),
      role: 'user',
      content: userMessage,
      timestamp: new Date()
    }
    setMessages(prev => [...prev, newUserMessage])
    setIsLoading(true)

    try {
      const response = await axios.post(`${API_BASE_URL}/chat`, {
        query: userMessage,
        top_k: 3,
        mode
      })

      console.log('chat response', response.data)

      const answerText = response.data.answer && response.data.answer.trim()
        ? response.data.answer
        : 'No answer was returned from the backend. Check the browser console for more details.'

      const assistantMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: answerText,
        sources: response.data.sources || [],
        timestamp: new Date()
      }
      
      setMessages(prev => [...prev, assistantMessage])
    } catch (err) {
      console.error('Error sending message:', err)
      setError(err.response?.data?.detail || err.message || 'Failed to get response from server')
      
      const errorMessage = {
        id: Date.now() + 1,
        role: 'assistant',
        content: `Error: ${err.response?.data?.detail || err.message || 'Failed to get response. Please check if the backend server is running.'}`,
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
    setError(null)
  }

  const toggleTheme = () => {
    setTheme(prev => (prev === 'light' ? 'dark' : 'light'))
    document.documentElement.setAttribute('data-theme', theme === 'light' ? 'dark' : 'light')
  }

  const formatSourcePath = (source) => {
    if (typeof source === 'string') {
      return source
    }
    if (source?.source_path) {
      return source.source_path
    }
    if (source?.filename) {
      return source.filename
    }
    return 'Unknown source'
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
              </div>
              <div className={`message-text ${message.isError ? 'error-text' : ''}`}>
                {message.content}
              </div>
              
              {message.role === 'assistant' && message.sources && message.sources.length > 0 && (
                <div className="sources-section">
                  <div className="sources-header">Sources</div>
                  <div className="sources-list">
                    {message.sources.map((source, idx) => (
                      <span key={idx} className="source-chip" title={formatSourcePath(source)}>
                        📄 {formatSourcePath(source)}
                        {source.chunk_index !== undefined && (
                          <span className="source-meta"> • chunk {source.chunk_index}</span>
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

      {error && (
        <div className="error-banner">
          {error}
        </div>
      )}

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
