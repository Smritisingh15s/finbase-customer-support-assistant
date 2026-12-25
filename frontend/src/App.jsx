import { useEffect, useRef, useState } from 'react'
import ChatInput from './components/ChatInput.jsx'
import ChatWindow from './components/ChatWindow.jsx'
import Header from './components/Header.jsx'
import SourcePanel from './components/SourcePanel.jsx'
import { askQuestion, clearConversation, getHealth } from './services/api.js'

export default function App() {
  const [turns, setTurns] = useState([]) // { id, question, reply?, error? }
  const [openSource, setOpenSource] = useState(null) // { turnId, source }
  const [missing, setMissing] = useState([])
  const conversationId = useRef(null)
  const pending = useRef(null)
  const nextId = useRef(1)
  const input = useRef(null)

  const busy = turns.some((t) => !t.reply && !t.error)

  useEffect(() => {
    getHealth()
      .then(({ documents }) =>
        setMissing(Object.keys(documents).filter((name) => !/unchanged|indexed/.test(documents[name]))),
      )
      .catch(() => {}) // a real problem shows up when a question is asked
  }, [])

  async function ask(question, retryId) {
    if (busy) return
    const id = retryId ?? nextId.current++
    setTurns((all) =>
      retryId ? all.map((t) => (t.id === id ? { id, question } : t)) : [...all, { id, question }],
    )
    const controller = new AbortController()
    pending.current = controller
    const update = (change) => setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...change } : t)))
    try {
      const reply = await askQuestion(question, conversationId.current, controller.signal)
      conversationId.current = reply.conversation_id
      update({ reply })
    } catch (error) {
      if (error.name !== 'AbortError') update({ error: error.message })
    }
  }

  function startAgain() {
    pending.current?.abort()
    if (conversationId.current) clearConversation(conversationId.current).catch(() => {})
    conversationId.current = null
    setTurns([])
    setOpenSource(null)
    input.current?.focus()
  }

  return (
    <div className={openSource ? 'app app-with-source' : 'app'}>
      <Header onStartAgain={turns.length ? startAgain : null} />
      <main className="conversation">
        {missing.length > 0 && (
          <p className="notice">
            Some policy documents aren’t loaded, so questions about them can’t be answered: {missing.join(', ')}.
          </p>
        )}
        <ChatWindow turns={turns} onAsk={ask} openSource={openSource} onOpenSource={setOpenSource} />
      </main>
      <ChatInput ref={input} onAsk={ask} busy={busy} />
      {openSource && <SourcePanel source={openSource.source} onClose={() => setOpenSource(null)} />}
    </div>
  )
}
