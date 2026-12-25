import { useEffect, useRef } from 'react'
import { documentUrl } from '../services/api.js'

/** "Tenure: 1 year; Rate: 7.50%" rows back into a table, if every row fits. */
function parseTable(excerpt) {
  const rows = excerpt.split('\n').map((row) =>
    row.split('; ').map((cell) => {
      const at = cell.indexOf(': ')
      return at > 0 ? [cell.slice(0, at), cell.slice(at + 2)] : null
    }),
  )
  const header = rows[0].map((cell) => cell?.[0])
  const regular = rows.every(
    (row) => row.length === header.length && row.every((cell, i) => cell && cell[0] === header[i]),
  )
  return regular ? { header, rows: rows.map((row) => row.map((cell) => cell[1])) } : null
}

function Excerpt({ source }) {
  const table = source.kind === 'table' ? parseTable(source.excerpt) : null
  if (!table) return source.excerpt.split('\n').map((line, i) => <p key={i}>{line}</p>)
  return (
    <div className="excerpt-table" tabIndex={0} role="region" aria-label="Policy table">
      <table>
        <thead>
          <tr>{table.header.map((name) => <th key={name} scope="col">{name}</th>)}</tr>
        </thead>
        <tbody>
          {table.rows.map((row, i) => (
            <tr key={i}>{row.map((value, j) => <td key={j}>{value}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const pages = ({ page, page_end: end }) => (end > page ? `Pages ${page}–${end}` : `Page ${page}`)

export default function SourcePanel({ source, onClose }) {
  const panel = useRef(null)

  useEffect(() => {
    const opener = document.activeElement
    panel.current.focus()
    return () => opener?.isConnected && opener.focus()
  }, [source])

  useEffect(() => {
    const onKey = (event) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <aside className="source-panel" ref={panel} tabIndex={-1} aria-labelledby="source-title">
      <div className="source-panel-top">
        <p>
          Source {source.number}. {pages(source)}
        </p>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
      <h2 id="source-title">{source.title}</h2>
      <p className="source-section">{source.section}</p>
      {source.clause && <p className="stamp">{source.clause}</p>}
      <div className="excerpt">
        <Excerpt source={source} />
      </div>
      <p className="source-facts">
        {source.effective && <>In force from {source.effective}. </>}
        {source.repeats > 0 && <>The document repeats this in {source.repeats} other places.</>}
      </p>
      <a href={documentUrl(source)} target="_blank" rel="noreferrer">
        Open {source.document} at page {source.page}
      </a>
    </aside>
  )
}
