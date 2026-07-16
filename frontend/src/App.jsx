import { useEffect, useState } from 'react'
import {
  ResponsiveContainer, LineChart, Line, BarChart, Bar, XAxis, YAxis,
  CartesianGrid, Tooltip, ReferenceLine, Cell,
} from 'recharts'
import './App.css'

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

const C = { series1: 'var(--series-1)' }

function useApi(path, intervalMs = 5000) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    let alive = true
    const load = () =>
      fetch(`${API}${path}`)
        .then((r) => r.json())
        .then((d) => alive && (setData(d), setError(null)))
        .catch((e) => alive && setError(e.message))
    load()
    const t = intervalMs ? setInterval(load, intervalMs) : null
    return () => { alive = false; if (t) clearInterval(t) }
  }, [path, intervalMs])
  return { data, error }
}

const Stat = ({ label, value, sub }) => (
  <div className="stat">
    <div className="stat-label">{label}</div>
    <div className="stat-value">{value}</div>
    {sub && <div className="stat-sub">{sub}</div>}
  </div>
)

const Card = ({ title, children, wide }) => (
  <section className={`card${wide ? ' wide' : ''}`}>
    <h2>{title}</h2>
    {children}
  </section>
)

const axisProps = {
  stroke: 'var(--muted)', fontSize: 11,
  tickLine: false, axisLine: { stroke: 'var(--baseline)' },
}
const gridProps = { stroke: 'var(--grid)', vertical: false }
const tooltipStyle = {
  contentStyle: {
    background: 'var(--surface-1)', border: '1px solid var(--grid)',
    borderRadius: 8, fontSize: 12, color: 'var(--text-primary)',
  },
}

const pctFmt = (v) => `${(v * 100).toFixed(1)}%`
const inr = (v) => `₹${Number(v).toLocaleString('en-IN')}`

function CustomerAnalytics({ stats }) {
  if (!stats) return null
  return (
    <>
      <div className="stat-row">
        <Stat label="Total scoring requests" value={stats.total_requests.toLocaleString()} />
        <Stat label="Approval rate" value={pctFmt(stats.approval_rate)}
          sub={`${stats.approved.toLocaleString()} approved`} />
        <Stat label="Decline rate" value={pctFmt(stats.decline_rate)}
          sub={`${stats.declined.toLocaleString()} declined`} />
        <Stat label="Avg credit score" value={stats.avg_credit_score} />
        <Stat label="Avg credit limit" value={inr(stats.avg_credit_limit)} />
      </div>
      <Card title="Daily traffic" wide>
        <ResponsiveContainer width="100%" height={200}>
          <LineChart data={stats.daily_traffic} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="date" {...axisProps} />
            <YAxis {...axisProps} />
            <Tooltip {...tooltipStyle} />
            <Line isAnimationActive={false} type="monotone" dataKey="requests" stroke={C.series1}
              strokeWidth={2} dot={{ r: 3 }} name="Requests" />
          </LineChart>
        </ResponsiveContainer>
      </Card>
    </>
  )
}

function ModelAnalytics({ model }) {
  if (!model) return null
  const prod = model.models.find((m) => m.name === model.production_model)
  const roc = prod.roc_points.map(([fpr, tpr]) => ({ fpr, tpr }))
  const fi = model.feature_importance.slice(0, 10)
  const [[tn, fp], [fn, tp]] = prod.confusion_matrix
  return (
    <>
      <div className="stat-row">
        <Stat label="Production model" value={model.production_model.replace('_', ' ')} />
        <Stat label="ROC-AUC" value={prod.roc_auc} />
        <Stat label="Precision" value={prod.precision} />
        <Stat label="Recall" value={prod.recall} />
        <Stat label="F1 score" value={prod.f1} />
      </div>
      <div className="grid-2">
        <Card title="ROC curve">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={roc} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="fpr" type="number" domain={[0, 1]} {...axisProps} />
              <YAxis dataKey="tpr" type="number" domain={[0, 1]} {...axisProps} />
              <Tooltip {...tooltipStyle}
                formatter={(v) => v.toFixed(3)} labelFormatter={(v) => `FPR ${Number(v).toFixed(3)}`} />
              <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]}
                stroke="var(--baseline)" strokeDasharray="4 4" />
              <Line isAnimationActive={false} type="monotone" dataKey="tpr" stroke={C.series1}
                strokeWidth={2} dot={false} name="True positive rate" />
            </LineChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Feature importance (permutation, top 10)">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={fi} layout="vertical"
              margin={{ top: 4, right: 16, left: 110, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" horizontal={false} />
              <XAxis type="number" {...axisProps} />
              <YAxis type="category" dataKey="feature" width={110}
                {...axisProps} fontSize={10} />
              <Tooltip {...tooltipStyle} />
              <Bar isAnimationActive={false} dataKey="importance" fill={C.series1} radius={[0, 4, 4, 0]}
                barSize={12} name="AUC drop" />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
      <Card title={`Confusion matrix — ${model.production_model.replace('_', ' ')} (test set)`}>
        <table className="cm">
          <thead>
            <tr><th></th><th>Predicted good</th><th>Predicted default</th></tr>
          </thead>
          <tbody>
            <tr><th>Actual good</th>
              <td className="cm-good">{tn.toLocaleString()} <span>TN</span></td>
              <td>{fp.toLocaleString()} <span>FP</span></td></tr>
            <tr><th>Actual default</th>
              <td>{fn.toLocaleString()} <span>FN</span></td>
              <td className="cm-good">{tp.toLocaleString()} <span>TP</span></td></tr>
          </tbody>
        </table>
        <p className="footnote">
          Data source: {model.data_source} · {model.n_rows.toLocaleString()} rows ·
          default rate {pctFmt(model.default_rate)} · {model.cv_folds}-fold CV
        </p>
      </Card>
    </>
  )
}

function ScoreDistribution({ dist }) {
  if (!dist) return null
  const risk = [
    { name: 'High risk (<620)', count: dist.risk_categories.high_risk_below_620 },
    { name: 'Medium (620–719)', count: dist.risk_categories.medium_620_719 },
    { name: 'Low (720–789)', count: dist.risk_categories.low_720_789 },
    { name: 'Prime (790+)', count: dist.risk_categories.prime_790_plus },
  ]
  const approval = [
    { name: 'Approved', count: dist.approval.approved },
    { name: 'Declined', count: dist.approval.declined },
  ]
  const empty = !dist.histogram.length
  return (
    <div className="grid-3">
      <Card title="Credit score histogram">
        {empty ? <p className="footnote">No scoring traffic yet.</p> : (
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={dist.histogram} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="bucket" {...axisProps} fontSize={9} />
              <YAxis {...axisProps} />
              <Tooltip {...tooltipStyle} />
              <Bar isAnimationActive={false} dataKey="count" fill={C.series1} radius={[4, 4, 0, 0]} name="Customers" />
            </BarChart>
          </ResponsiveContainer>
        )}
      </Card>
      <Card title="Risk categories">
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={risk} layout="vertical"
            margin={{ top: 8, right: 16, left: 100, bottom: 0 }}>
            <CartesianGrid stroke="var(--grid)" horizontal={false} />
            <XAxis type="number" {...axisProps} />
            <YAxis type="category" dataKey="name" width={100} {...axisProps} fontSize={10} />
            <Tooltip {...tooltipStyle} />
            <Bar isAnimationActive={false} dataKey="count" fill={C.series1} radius={[0, 4, 4, 0]} barSize={16} name="Customers" />
          </BarChart>
        </ResponsiveContainer>
      </Card>
      <Card title="Approval distribution">
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={approval} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="name" {...axisProps} />
            <YAxis {...axisProps} />
            <Tooltip {...tooltipStyle} />
            <Bar isAnimationActive={false} dataKey="count" radius={[4, 4, 0, 0]} barSize={48} name="Requests">
              <Cell fill="var(--series-2)" />
              <Cell fill="var(--series-6)" />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card>
    </div>
  )
}

function Performance({ perf }) {
  if (!perf) return null
  return (
    <div className="stat-row">
      <Stat label="Avg latency" value={`${perf.avg_ms} ms`}
        sub={`${perf.sample_size.toLocaleString()} samples`} />
      <Stat label="p50 latency" value={`${perf.p50_ms} ms`} />
      <Stat label="p95 latency" value={`${perf.p95_ms} ms`} />
      <Stat label="p99 latency" value={`${perf.p99_ms} ms`}
        sub={perf.p99_ms < 100 ? 'within 100ms target' : 'over 100ms target'} />
      <Stat label="Cache hit ratio" value={pctFmt(perf.cache_hit_ratio)}
        sub={`backend: ${perf.cache_backend}`} />
      <Stat label="Requests / sec" value={perf.requests_per_second_1m}
        sub="last 60s" />
    </div>
  )
}

export default function App() {
  const stats = useApi('/admin/stats')
  const model = useApi('/admin/model', 0)
  const dist = useApi('/admin/distribution')
  const perf = useApi('/admin/performance')
  const offline = stats.error && !stats.data

  return (
    <div className="viz-root">
      <header>
        <h1>BNPL Credit Scoring — Admin</h1>
        <span className={`pill ${offline ? 'pill-down' : 'pill-up'}`}>
          {offline ? 'API offline' : 'live · refreshing every 5s'}
        </span>
      </header>
      {offline ? (
        <p className="footnote">
          Cannot reach the scoring API at {API}. Start it with{' '}
          <code>uvicorn backend.app.main:app</code>.
        </p>
      ) : (
        <>
          <h3 className="section">Performance</h3>
          <Performance perf={perf.data} />
          <h3 className="section">Customer analytics</h3>
          <CustomerAnalytics stats={stats.data} />
          <h3 className="section">Score distribution</h3>
          <ScoreDistribution dist={dist.data} />
          <h3 className="section">Model analytics</h3>
          <ModelAnalytics model={model.data} />
        </>
      )}
    </div>
  )
}
