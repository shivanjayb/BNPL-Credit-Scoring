import { useEffect, useState } from 'react'
import { useApi } from '../api.js'
import { DECLINE, dateTime, inr } from '../format.js'
import { Slip } from '../Slip.jsx'
import { Choice, Customer, Loading, Pager, Problem, Status } from '../ui.jsx'

const SIZE = 25

export function DecisionDetail({ id, cutoff }) {
  const { data: d, error, reload } = useApi(`/decisions/${encodeURIComponent(id)}`)
  return (
    <div className="detail">
      <a href="#/decisions">All decisions</a>
      {error && <Problem error={error} retry={error.status === 404 ? null : reload} />}
      {!d && !error && <Loading />}
      {d && !error && (
        <>
          <h1><Customer last4={d.phone_last4} /> <small>{dateTime(d.created_at)}</small></h1>
          <Slip decision={d} cutoff={cutoff} onAccepted={reload} />
        </>
      )}
    </div>
  )
}

export default function Decisions() {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)

  useEffect(() => {
    // only search once there is something the API can match on
    const n = text.replace(/\D/g, '').length
    if (text.trim() && n !== 4 && n < 10) return undefined
    const t = setTimeout(() => { setQ(text.trim()); setOffset(0) }, 250)
    return () => clearTimeout(t)
  }, [text])

  const params = new URLSearchParams({ limit: SIZE, offset })
  if (q) params.set('q', q)
  if (status) params.set('status', status)
  const { data, error, stale, reload } = useApi(`/decisions?${params}`)
  const filtered = q || status

  return (
    <>
      <h1>Decisions</h1>
      <div className="filters">
        <div className="field">
          <label htmlFor="search">Find by phone number or last 4 digits</label>
          <input id="search" type="search" inputMode="tel" value={text}
            onChange={(e) => setText(e.target.value)} />
        </div>
        <Choice label="Outcome" value={status}
          options={[['', 'All'], ['approved', 'Approved'], ['declined', 'Declined']]}
          onChange={(v) => { setStatus(v); setOffset(0) }} />
      </div>
      {error && <Problem error={error} retry={reload} />}
      {!data && !error && <Loading />}
      {data && !error && (data.total === 0 ? (
        <div className="empty">
          {filtered
            ? <><p>No decisions match.</p><button type="button" className="quiet"
              onClick={() => { setText(''); setQ(''); setStatus('') }}>Clear filters</button></>
            : <><p>No decisions yet.</p><a href="#/">Check a customer</a></>}
        </div>
      ) : (
        <div className={stale ? 'sheet stale' : 'sheet'}>
          <table className="rows">
            <thead><tr>
              <th>Customer</th><th>Outcome</th><th className="n">Purchase</th>
              <th className="n">Score</th><th className="n wide-only">Limit</th>
              <th className="wide-only">Repayment plan</th><th className="wide-only">Checked</th>
            </tr></thead>
            <tbody>
              {data.items.map((d) => (
                <tr key={d.id}>
                  <td><a className="row-link" href={`#/decisions/${d.id}`}>
                    <Customer last4={d.phone_last4} /></a>
                    <small className="narrow-only">{dateTime(d.created_at)}</small></td>
                  <td><Status kind={d.approved ? 'good' : 'bad'}>{d.approved ? 'Approved' : 'Declined'}</Status>
                    {!d.approved && <small>{DECLINE[d.decline_code]}</small>}</td>
                  <td className="n">{inr(d.purchase_amount)}</td>
                  <td className="n">{d.credit_score}</td>
                  <td className="n wide-only">{inr(d.max_credit_limit)}</td>
                  <td className="wide-only">{d.loan_id ? 'Started' : d.approved ? 'Not started' : ''}</td>
                  <td className="wide-only">{dateTime(d.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={offset} size={SIZE} total={data.total} onChange={setOffset} />
        </div>
      ))}
    </>
  )
}
