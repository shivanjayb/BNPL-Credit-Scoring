export function Legend({ items }) {
  return (
    <ul className="legend">
      {items.map(([color, text]) => (
        <li key={text}><i style={{ background: color }} />{text}</li>
      ))}
    </ul>
  )
}

export function AsTable({ head, rows }) {
  return (
    <details className="as-table">
      <summary>Show as table</summary>
      <div><table>
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={head[i]}>{c}</td>)}</tr>)}</tbody>
      </table></div>
    </details>
  )
}

/** Horizontal bars with the value printed at the tip. */
export function Bars({ rows, format = String }) {
  const max = Math.max(...rows.map((r) => r.value), 1e-9)
  return (
    <ul className="bars">
      {rows.map((r) => (
        <li key={r.label}>
          <span>{r.label}</span>
          <span className="track"><i style={{ width: `${Math.max(0, r.value / max) * 100}%`, background: r.color }} />
            <b>{format(r.value)}</b></span>
        </li>
      ))}
    </ul>
  )
}
