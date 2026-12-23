import { num } from './format.js'

export function Status({ kind, children }) {
  return (
    <span className={`status status-${kind}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        {{
          good: <path d="M3 8.5 6.5 12 13 4.5" />,
          bad: <path d="M4 4l8 8M12 4l-8 8" />,
          wait: <path d="M8 4.5V8l2.5 1.5M8 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13" />,
        }[kind]}
      </svg>
      {children}
    </span>
  )
}

export const Customer = ({ last4 }) => (
  <span className="customer"><span aria-hidden="true">•••• </span>
    <span className="sr">Phone ending </span>{last4}</span>
)

export function Problem({ error, retry }) {
  return (
    <div className="problem" role="alert">
      <p>{error.message}</p>
      {retry && <button type="button" className="quiet" onClick={retry}>Try again</button>}
    </div>
  )
}

export const Loading = ({ label = 'Loading' }) => <p className="loading" role="status">{label}…</p>

/** Single-choice filter shown as a row of buttons. */
export function Choice({ label, options, value, onChange }) {
  return (
    <div className="choice" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={text} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  )
}

export function Pager({ offset, size, total, onChange }) {
  if (total <= size) return null
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="quiet" disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - size))}>Previous</button>
      <span>{num(offset + 1)}–{num(Math.min(offset + size, total))} of {num(total)}</span>
      <button type="button" className="quiet" disabled={offset + size >= total}
        onClick={() => onChange(offset + size)}>Next</button>
    </nav>
  )
}

export function Figures({ items }) {
  return (
    <dl className="figures">
      {items.map(({ label, value, note, tone }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd className={tone}>{value}</dd>
          {note && <dd className="note">{note}</dd>}
        </div>
      ))}
    </dl>
  )
}
