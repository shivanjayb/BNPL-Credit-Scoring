import { useState } from 'react'
import { request, useApi } from '../api.js'
import { PLAN, day, daysFromToday, inr, inrRound, num } from '../format.js'
import { Choice, Customer, Figures, Loading, Pager, Problem, Status } from '../ui.jsx'

const SIZE = 25
const STATUS = {
  active: ['wait', 'On track'], overdue: ['bad', 'Overdue'], paid: ['good', 'Paid off'],
}

function dueText(date) {
  const n = daysFromToday(date)
  if (n === 0) return 'Due today'
  const count = `${Math.abs(n)} day${Math.abs(n) === 1 ? '' : 's'}`
  return n > 0 ? `Due in ${count}` : `${count} late`
}

function Loan({ loan, onChanged }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const next = loan.installments.find((i) => i.status !== 'paid')
  const [kind, text] = STATUS[loan.status]

  const pay = async () => {
    setBusy(true)
    setError(null)
    try {
      await request(`/loans/${loan.id}/installments/${next.seq}/pay`, { method: 'POST' })
      setAsking(false)
      await onChanged()
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  return (
    <li className="loan">
      <div className="loan-who">
        <h2><a href={`#/decisions/${loan.decision_id}`}><Customer last4={loan.phone_last4} /></a></h2>
        <Status kind={kind}>{text}</Status>
        <p className="muted">{inr(loan.principal)} purchase, {PLAN[loan.plan_type].toLowerCase()
          .replace('emi', 'EMI')}</p>
      </div>
      <ol className="stamps">
        {loan.installments.map((i) => (
          <li key={i.seq} className={i.status}>
            <b>{inr(i.amount)}</b>
            <span>{i.paid_at ? `Paid ${day(i.paid_at)}` : day(i.due_date)}</span>
          </li>
        ))}
      </ol>
      <div className="loan-act">
        {next && (asking ? (
          <>
            <p>Received {inr(next.amount)}?</p>
            <button type="button" className="primary" onClick={pay} disabled={busy}>
              {busy ? 'Saving…' : 'Yes, mark paid'}</button>
            <button type="button" className="quiet" onClick={() => setAsking(false)}
              disabled={busy}>Cancel</button>
          </>
        ) : (
          <>
            <p className={next.status === 'overdue' ? 'late' : 'muted'}>{dueText(next.due_date)}</p>
            <button type="button" className="quiet" onClick={() => setAsking(true)}>
              Mark {inr(next.amount)} paid</button>
          </>
        ))}
        {error && <p className="field-error" role="alert">{error}</p>}
      </div>
    </li>
  )
}

export default function Repayments() {
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const params = new URLSearchParams({ limit: SIZE, offset })
  if (status) params.set('status', status)
  const { data, error, stale, reload } = useApi(`/loans?${params}`)
  if (!data) return <><h1>Repayments</h1>{error ? <Problem error={error} retry={reload} /> : <Loading />}</>

  const all = data.counts.active + data.counts.overdue + data.counts.paid
  return (
    <>
      <h1>Repayments</h1>
      {error && <Problem error={error} retry={reload} />}
      {all === 0 ? (
        <div className="empty"><p>No repayment plans yet. Approve a customer, then start their plan.</p>
          <a href="#/">Check a customer</a></div>
      ) : (
        <>
          <Figures items={[
            { label: 'Still to collect', value: inrRound(data.outstanding) },
            { label: 'Overdue', value: inrRound(data.overdue), tone: data.overdue ? 'late' : '' },
            { label: 'Collected', value: inrRound(data.collected) },
          ]} />
          <Choice label="Status" value={status}
            options={[['', `All ${num(all)}`], ['overdue', `Overdue ${num(data.counts.overdue)}`],
              ['active', `On track ${num(data.counts.active)}`], ['paid', `Paid off ${num(data.counts.paid)}`]]}
            onChange={(v) => { setStatus(v); setOffset(0) }} />
          {data.total === 0 ? <div className="empty"><p>No plans with this status.</p></div> : (
            <div className={stale ? 'sheet stale' : 'sheet'}>
              <ul className="loans">
                {data.items.map((l) => <Loan key={l.id} loan={l} onChanged={reload} />)}
              </ul>
              <Pager offset={offset} size={SIZE} total={data.total} onChange={setOffset} />
            </div>
          )}
        </>
      )}
    </>
  )
}
