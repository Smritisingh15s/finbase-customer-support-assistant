import { useEffect, useRef } from 'react'
import ChatMessage from './ChatMessage.jsx'
import SuggestedQuestions from './SuggestedQuestions.jsx'

export default function ChatWindow({ turns, onAsk, openSource, onOpenSource }) {
  const latest = useRef(null)

  // Bring each new question to the top, so its answer is read from the start.
  useEffect(() => {
    if (!turns.length) return
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    latest.current?.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' })
  }, [turns.length])

  if (!turns.length) return <SuggestedQuestions onAsk={onAsk} />
  return (
    <ol className="turns" aria-live="polite">
      {turns.map((turn, i) => (
        <li key={turn.id} ref={i === turns.length - 1 ? latest : null}>
          <ChatMessage
            turn={turn}
            openSource={openSource?.turnId === turn.id ? openSource.source : null}
            onOpenSource={(source) => onOpenSource({ turnId: turn.id, source })}
            onRetry={() => onAsk(turn.question, turn.id)}
          />
        </li>
      ))}
    </ol>
  )
}
