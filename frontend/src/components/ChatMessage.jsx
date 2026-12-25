import ErrorMessage from './ErrorMessage.jsx'
import LoadingIndicator from './LoadingIndicator.jsx'
import SourceReferences from './SourceReferences.jsx'

/** Turns "**bold**" and "[1]" into elements. Never uses raw HTML. */
function inline(text, sources, onOpenSource) {
  return text.replace(/\s+(?=\[\d+\])/g, '').split(/(\*\*[^*]+\*\*|\[\d+\])/).map((part, i) => {
    const citation = part.match(/^\[(\d+)\]$/)
    if (citation) {
      const source = sources.find((s) => s.number === Number(citation[1]))
      if (!source) return null
      return (
        <button
          key={i}
          type="button"
          className="citation"
          aria-label={`Show source ${source.number}: ${source.title}, page ${source.page}`}
          onClick={() => onOpenSource(source)}
        >
          {source.number}
        </button>
      )
    }
    return part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part
  })
}

function AnswerText({ text, sources, onOpenSource }) {
  const blocks = []
  for (const line of text.split('\n').map((l) => l.trim()).filter(Boolean)) {
    const item = line.match(/^[-•*]\s+(.*)$/)
    const last = blocks.at(-1)
    if (!item) blocks.push(line)
    else if (Array.isArray(last)) last.push(item[1])
    else blocks.push([item[1]])
  }
  return blocks.map((block, i) =>
    Array.isArray(block) ? (
      <ul key={i}>
        {block.map((item, j) => (
          <li key={j}>{inline(item, sources, onOpenSource)}</li>
        ))}
      </ul>
    ) : (
      <p key={i}>{inline(block, sources, onOpenSource)}</p>
    ),
  )
}

export default function ChatMessage({ turn, openSource, onOpenSource, onRetry }) {
  const { question, reply, error } = turn
  return (
    <article className="turn">
      <h2 className="question">{question}</h2>
      <div className={`answer ${reply ? `answer-${reply.status}` : ''}`}>
        {reply && (
          <>
            <AnswerText text={reply.answer} sources={reply.sources} onOpenSource={onOpenSource} />
            <SourceReferences sources={reply.sources} openSource={openSource} onOpenSource={onOpenSource} />
          </>
        )}
        {error && <ErrorMessage message={error} onRetry={onRetry} />}
        {!reply && !error && <LoadingIndicator />}
      </div>
    </article>
  )
}
