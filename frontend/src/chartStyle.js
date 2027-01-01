/** Shared recharts settings, so every chart reads the same. */
export const axis = {
  stroke: 'var(--ink-3)', fontSize: 13, tickLine: false, axisLine: { stroke: 'var(--line-2)' },
}
export const grid = { stroke: 'var(--line)', vertical: false }
export const tooltip = {
  contentStyle: {
    background: 'var(--sheet)', border: '1px solid var(--line-2)', borderRadius: 4,
    fontSize: 14, color: 'var(--ink)',
  },
  itemStyle: { color: 'var(--ink)' },
  cursor: { fill: 'var(--line)', opacity: 0.5 },
}
