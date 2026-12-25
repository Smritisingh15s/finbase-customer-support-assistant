import { pages } from './SourcePanel.jsx'

export default function SourceReferences({ sources, openSource, onOpenSource }) {
  if (!sources.length) return null
  return (
    <section className="sources" aria-label="Sources">
      <h3>From the policy documents</h3>
      <ul>
        {sources.map((source) => (
          <li key={source.number}>
            <button type="button" aria-pressed={openSource === source} onClick={() => onOpenSource(source)}>
              <span className="source-number">{source.number}</span>
              <span className="source-name">
                <strong>{source.title}</strong>
                <span>{source.section}</span>
              </span>
              <span className="source-page">{pages(source)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
