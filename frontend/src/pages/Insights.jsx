import { useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { useApi } from '../api.js'
import { axis, grid, tooltip } from '../chartStyle.js'
import { AsTable, Bars, Legend } from '../charts.jsx'
import { DECLINE, day, inrRound, num, pct } from '../format.js'
import { Choice, Figures, Loading, Problem } from '../ui.jsx'

const RANGES = [[7, '7 days'], [30, '30 days'], [90, '90 days']]

export default function Insights({ cutoff }) {
  const [days, setDays] = useState(30)
  const stats = useApi(`/admin/stats?days=${days}`, { every: 10000 })
  const dist = useApi(`/admin/distribution?days=${days}`, { every: 10000 })
  const s = stats.data
  const d = dist.data
  const error = stats.error || dist.error
  const reload = () => { stats.reload(); dist.reload() }

  // bars sit at the middle of their range so the cutoff line lands at its true position
  const hist = d?.histogram.map((b) => ({ ...b, mid: b.from + 25 }))

  return (
    <>
      <h1>Insights</h1>
      <Choice label="Period" options={RANGES} value={days} onChange={setDays} />
      {error && <Problem error={error} retry={reload} />}
      {(!s || !d) && !error && <Loading />}
      {s && d && (s.total_requests === 0 ? (
        <div className="empty"><p>No credit checks in this period.</p>
          <a href="#/">Check a customer</a></div>
      ) : (
        <div className={stats.stale || dist.stale ? 'stale' : undefined}>
          <Figures items={[
            { label: 'Credit checks', value: num(s.total_requests) },
            { label: 'Approval rate', value: pct(s.approval_rate, 1),
              note: `${num(s.approved)} approved, ${num(s.declined)} declined` },
            { label: 'Average score', value: Math.round(s.avg_credit_score) },
            { label: 'Average limit', value: inrRound(s.avg_credit_limit),
              note: 'Customers above the cutoff' },
          ]} />

          <div className="sheet charts">
            <section className="full">
              <h2>Checks per day</h2>
              <Legend items={[['var(--yes)', 'Approved'], ['var(--no)', 'Declined']]} />
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={s.daily_traffic} margin={{ top: 8, right: 0, left: -20, bottom: 0 }}>
                  <CartesianGrid {...grid} />
                  <XAxis dataKey="date" {...axis} tickFormatter={day} minTickGap={24} />
                  <YAxis {...axis} allowDecimals={false} />
                  <Tooltip {...tooltip} labelFormatter={day} />
                  <Bar isAnimationActive={false} dataKey="approved" name="Approved" stackId="a"
                    fill="var(--yes)" maxBarSize={24} stroke="var(--sheet)" strokeWidth={1} />
                  <Bar isAnimationActive={false} dataKey="declined" name="Declined" stackId="a"
                    fill="var(--no)" maxBarSize={24} radius={[4, 4, 0, 0]}
                    stroke="var(--sheet)" strokeWidth={1} />
                </BarChart>
              </ResponsiveContainer>
              <AsTable head={['Day', 'Approved', 'Declined']}
                rows={s.daily_traffic.map((t) => [day(t.date), t.approved, t.declined])} />
            </section>

            <section>
              <h2>Score spread</h2>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={hist} margin={{ top: 20, right: 0, left: -20, bottom: 0 }} barCategoryGap={2}>
                  <CartesianGrid {...grid} />
                  <XAxis dataKey="mid" type="number" domain={[300, 900]} {...axis}
                    ticks={[300, 400, 500, 600, 700, 800, 900]} />
                  <YAxis {...axis} allowDecimals={false} />
                  <Tooltip {...tooltip} labelFormatter={(_, p) => `Score ${p?.[0]?.payload.bucket ?? ''}`} />
                  <Bar isAnimationActive={false} dataKey="count" name="Checks" barSize={20}
                    radius={[4, 4, 0, 0]} fill="var(--yes)" />
                  <ReferenceLine x={cutoff} stroke="var(--ink-2)" strokeDasharray="6 4" strokeWidth={1.5}
                    label={{ value: `Cutoff ${cutoff}`, position: 'top', fill: 'var(--ink-2)', fontSize: 13 }} />
                </BarChart>
              </ResponsiveContainer>
              <AsTable head={['Score', 'Checks']} rows={d.histogram.map((b) => [b.bucket, b.count])} />
            </section>

            <section>
              <h2>Why customers were declined</h2>
              {s.decline_reasons.length === 0 ? <p className="muted">Nobody was declined.</p>
                : <Bars format={num} rows={s.decline_reasons.map((r) => (
                  { label: DECLINE[r.code], value: r.count, color: 'var(--no)' }))} />}
              <h2 className="second">Risk bands</h2>
              <Bars format={num} rows={[
                { label: 'Prime, 790 and up', value: d.risk_categories.prime_790_plus },
                { label: 'Low, 720 to 789', value: d.risk_categories.low_720_789 },
                { label: 'Medium, 620 to 719', value: d.risk_categories.medium_620_719 },
                { label: 'High, below 620', value: d.risk_categories.high_risk_below_620 },
              ].map((r) => ({ ...r, color: 'var(--yes)' }))} />
            </section>
          </div>
        </div>
      ))}
    </>
  )
}
