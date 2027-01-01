import { useState } from 'react'
import { request } from './api.js'
import { PLAN, inr, longDay, pct } from './format.js'
import { Status } from './ui.jsx'

const MIN = 300
const MAX = 900
const at = (score) => `${((score - MIN) / (MAX - MIN)) * 100}%`

/** The 300–900 score drawn as a ruler, with the approval cutoff marked. */
export function ScoreRuler({ score, cutoff }) {
  const ticks = Array.from({ length: 31 }, (_, i) => MIN + i * 20)
  const pass = score >= cutoff
  return (
    <div className={`ruler ${pass ? 'pass' : 'fail'}`} role="img"
      aria-label={`Credit score ${score} on a scale of 300 to 900. The approval cutoff is ${cutoff}.`}>
      <div className="ruler-score" style={{ '--at': at(score) }}><b>{score}</b></div>
      <div className="ruler-scale">
        <div className="ruler-zone" style={{ left: at(cutoff) }} />
        {ticks.map((t) => (
          <i key={t} className={t % 100 === 0 ? 'major' : undefined} style={{ left: at(t) }} />
        ))}
        <div className="ruler-cutoff" style={{ left: at(cutoff) }} />
        <div className="ruler-mark" style={{ left: at(score) }} />
      </div>
      <div className="ruler-labels">
        <span style={{ left: 0 }}>300</span>
        <span className="cut" style={{ left: at(cutoff) }}>{cutoff} to pass</span>
        <span style={{ left: '100%' }}>900</span>
      </div>
    </div>
  )
}

function Limit({ d }) {
  const owed = d.max_credit_limit - d.available_limit
  if (d.max_credit_limit === 0) return <p className="muted">No credit limit at this score.</p>
  const share = (v) => `${Math.min(100, (v / d.max_credit_limit) * 100)}%`
  return (
    <>
      <div className="limit-bar" aria-hidden="true">
        {owed > 0 && <span className="owed" style={{ width: share(owed) }} />}
        <span className="buy" style={{ width: share(Math.min(d.purchase_amount, d.available_limit)) }} />
      </div>
      <dl className="pairs">
        <div><dt>Credit limit</dt><dd>{inr(d.max_credit_limit)}</dd></div>
        {owed > 0 && <div><dt><i className="key owed" />Already owed</dt><dd>{inr(owed)}</dd></div>}
        <div><dt><i className="key buy" />This purchase</dt><dd>{inr(d.purchase_amount)}</dd></div>
        <div><dt>{d.approved ? 'Left after this purchase' : 'Available'}</dt>
          <dd>{inr(d.approved ? d.available_limit - d.purchase_amount : d.available_limit)}</dd></div>
      </dl>
    </>
  )
}

function Offer({ d, onAccepted }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const plan = d.suggested_repayment_plan
  const accept = async () => {
    setBusy(true)
    setError(null)
    try {
      const loan = await request(`/decisions/${d.id}/accept`, { method: 'POST' })
      onAccepted(loan.id)
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }
  return (
    <section className="offer">
      <h3>{PLAN[plan.type]}
        <span>{plan.interest_rate_pct ? `${plan.interest_rate_pct}% interest` : 'No interest'}</span></h3>
      <ol className="schedule">
        {plan.schedule.map((s) => (
          <li key={s.seq}><b>{inr(s.amount)}</b><span>{longDay(s.due_date)}</span></li>
        ))}
      </ol>
      {plan.total_payable !== d.purchase_amount && (
        <p className="muted">{inr(plan.total_payable)} in total, including {' '}
          {inr(Math.round((plan.total_payable - d.purchase_amount) * 100) / 100)} interest.</p>
      )}
      <div aria-live="polite">
        {d.loan_id ? (
          <p className="done"><Status kind="good">Plan started</Status>{' '}
            <a href="#/repayments">See repayments</a></p>
        ) : (
          <button type="button" className="primary" onClick={accept} disabled={busy}>
            {busy ? 'Starting plan…' : 'Start repayment plan'}
          </button>
        )}
        {error && <p className="field-error" role="alert">{error}</p>}
      </div>
    </section>
  )
}

const FACTOR_VALUE = {
  credit_utilization: (v) => pct(v),
  amount_to_income_ratio: (v) => pct(v, v < 0.1 ? 1 : 0),
  monthly_income: (v) => inr(Math.round(v)),
}
const show = (f, v) => (FACTOR_VALUE[f.code] ?? String)(v)

function Factors({ factors }) {
  const max = Math.max(40, ...factors.map((f) => Math.abs(f.impact)))
  return (
    <table className="factors">
      <thead><tr><th>Factor</th><th>Customer</th><th>Typical</th><th>Points</th></tr></thead>
      <tbody>
        {factors.map((f) => (
          <tr key={f.code}>
            <th scope="row">{f.label}</th>
            <td>{show(f, f.value)}</td>
            <td className="muted">{show(f, f.typical)}</td>
            <td className="points">
              <span className="diverge" aria-hidden="true">
                {f.impact !== 0 && <i className={f.impact > 0 ? 'up' : 'down'}
                  style={{ width: `${(Math.abs(f.impact) / max) * 50}%` }} />}
              </span>
              <span>{f.impact > 0 ? `+${f.impact}` : f.impact < 0 ? `−${-f.impact}` : 0}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Everything about one decision. Used at checkout and in the history. */
export function Slip({ decision: d, cutoff, onAccepted }) {
  const [headline, why] = d.reason.split(/: (.*)/s)
  return (
    <article className={`slip ${d.approved ? 'approved' : 'declined'}`}>
      <header>
        <h2>{headline} for {inr(d.purchase_amount)}</h2>
        <p>{why.charAt(0).toUpperCase() + why.slice(1)}.</p>
      </header>
      <ScoreRuler score={d.credit_score} cutoff={cutoff} />
      {d.approved && <Offer d={d} onAccepted={onAccepted} />}
      <section>
        <h3>Credit limit</h3>
        <Limit d={d} />
      </section>
      <section>
        <h3>Policy checks</h3>
        <ul className="checks">
          {d.checks.map((c) => (
            <li key={c.code}>
              <Status kind={c.passed ? 'good' : 'bad'}>{c.label}
                <span className="sr">{c.passed ? ', passed' : ', failed'}</span></Status>
              <span><b>{c.actual}</b><small>needs {c.required.toLowerCase()}</small></span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>What moved the score</h3>
        <p className="muted">How many points each factor adds or costs compared with a typical
          customer, changing one factor at a time.</p>
        <Factors factors={d.factors} />
      </section>
    </article>
  )
}

