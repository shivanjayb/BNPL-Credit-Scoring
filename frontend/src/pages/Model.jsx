import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { useApi } from '../api.js'
import { axis, grid, tooltip } from '../chartStyle.js'
import { AsTable, Bars } from '../charts.jsx'
import { FEATURE, MODEL, num, pct } from '../format.js'
import { Figures, Loading, Problem } from '../ui.jsx'

function Speed() {
  const { data: p, error, reload } = useApi('/admin/performance', { every: 5000 })
  if (error) return <Problem error={error} retry={reload} />
  if (!p) return <Loading />
  if (!p.sample_size) return <p className="muted">No checks since the API last started.</p>
  return (
    <>
      <dl className="pairs">
        <div><dt>Typical check (p50)</dt><dd>{p.p50_ms} ms</dd></div>
        <div><dt>Slowest 5% start at (p95)</dt><dd>{p.p95_ms} ms</dd></div>
        <div><dt>Slowest 1% start at (p99)</dt><dd>{p.p99_ms} ms</dd></div>
        <div><dt>Profiles served from cache</dt><dd>{pct(p.cache_hit_ratio)}</dd></div>
        <div><dt>Cache</dt><dd>{p.cache_backend === 'redis' ? 'Redis' : 'In memory'}</dd></div>
      </dl>
      <p className="muted">Server time for the last {num(p.sample_size)} checks. The target is p99
        under 100 ms{p.p99_ms < 100 ? ', and it is being met' : ', and it is being missed'}.</p>
    </>
  )
}

export default function Model() {
  const { data: m, error, reload } = useApi('/admin/model')
  if (!m) return <><h1>Model</h1>{error ? <Problem error={error} retry={reload} /> : <Loading />}</>

  const live = m.models.find((x) => x.name === m.production_model)
  const [[tn, fp], [fn, tp]] = live.confusion_matrix
  const roc = live.roc_points.map(([fpr, tpr]) => ({ fpr, tpr }))
  const synthetic = m.data_source.startsWith('synthetic')

  return (
    <>
      <h1>Model</h1>
      <p className="notice">{synthetic
        ? `Trained on synthetic data, so these results are not evidence of real-world accuracy.
          Add the Kaggle dataset and retrain before relying on them.`
        : `Trained and tested on real US borrowers from 2011. Customer histories in this app are
          still generated, so these results do not show how well it would score your customers.`}
      </p>
      <Figures items={[
        { label: 'Model in use', value: MODEL[live.name] ?? live.name },
        { label: 'ROC AUC', value: live.roc_auc, note: '0.5 is guessing, 1 is perfect' },
        { label: 'Defaults caught', value: pct(live.recall), note: 'Recall' },
        { label: 'Correct default flags', value: pct(live.precision), note: 'Precision' },
      ]} />
      <div className="sheet charts">
        <section>
          <h2>ROC curve</h2>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={roc} margin={{ top: 8, right: 8, left: -20, bottom: 16 }}>
              <CartesianGrid {...grid} />
              <XAxis dataKey="fpr" type="number" domain={[0, 1]} {...axis} tickFormatter={(v) => pct(v)}
                label={{ value: 'Good customers wrongly flagged', position: 'bottom', offset: 0, fill: 'var(--ink-3)', fontSize: 13 }} />
              <YAxis type="number" domain={[0, 1]} {...axis} tickFormatter={(v) => pct(v)} />
              <Tooltip {...tooltip} formatter={(v) => pct(v, 1)}
                labelFormatter={(v) => `Wrongly flagged: ${pct(Number(v), 1)}`} />
              <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--ink-2)"
                strokeWidth={1.5} strokeDasharray="6 4" />
              <Line isAnimationActive={false} dataKey="tpr" stroke="var(--yes)" strokeWidth={2}
                dot={false} name="Defaults caught" />
            </LineChart>
          </ResponsiveContainer>
          <p className="muted">The dashed line is random guessing.</p>
          <AsTable head={['Wrongly flagged', 'Defaults caught']}
            rows={roc.filter((_, i) => i % 9 === 0).map((r) => [pct(r.fpr, 1), pct(r.tpr, 1)])} />
        </section>
        <section>
          <h2>What the model relies on</h2>
          <p className="muted">Drop in AUC when a feature is shuffled.</p>
          <Bars format={(v) => v.toFixed(3)} rows={m.feature_importance.slice(0, 8).map((f) => (
            { label: FEATURE[f.feature] ?? f.feature, value: f.importance, color: 'var(--yes)' }))} />
        </section>
        <section>
          <h2>Results on held-out customers</h2>
          <table className="matrix">
            <thead><tr><td /><th scope="col">Predicted to repay</th><th scope="col">Predicted to default</th></tr></thead>
            <tbody>
              <tr><th scope="row">Repaid</th><td className="right">{num(tn)}</td><td>{num(fp)}</td></tr>
              <tr><th scope="row">Defaulted</th><td>{num(fn)}</td><td className="right">{num(tp)}</td></tr>
            </tbody>
          </table>
          <p className="muted">Shaded cells are correct predictions.</p>
        </section>
        <section>
          <h2>Models compared</h2>
          <table className="plain">
            <thead><tr><th>Model</th><th>AUC</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead>
            <tbody>{m.models.map((x) => (
              <tr key={x.name}><th scope="row">{MODEL[x.name] ?? x.name}</th><td>{x.roc_auc.toFixed(3)}</td>
                <td>{x.precision.toFixed(2)}</td><td>{x.recall.toFixed(2)}</td><td>{x.f1.toFixed(2)}</td></tr>
            ))}</tbody>
          </table>
          <p className="muted">{num(m.n_rows)} rows, {pct(m.default_rate, 1)} default
            rate, {m.cv_folds}-fold cross-validation.</p>
          <h2 className="second">Scoring speed</h2>
          <Speed />
        </section>
      </div>
    </>
  )
}
