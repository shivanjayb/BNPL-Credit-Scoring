import { useEffect, useRef, useState } from 'react'
import { request } from '../api.js'
import { Slip } from '../Slip.jsx'

const SAMPLES = [
  ['Strong history', '9800000000', '2400'],
  ['Fair history', '9800179964', '2400'],
  ['Low score', '9800509898', '2400'],
  ['Risky device', '9800059988', '2400'],
]

const digits = (s) => s.replace(/[\s\-()]/g, '').replace(/^\+/, '')

function validate(phone, amount) {
  const errors = {}
  const p = digits(phone)
  if (!p) errors.phone = "Enter the customer's phone number."
  else if (!/^\d+$/.test(p)) errors.phone = 'Use digits only.'
  else if (p.length < 10 || p.length > 15) errors.phone = 'Enter a phone number with at least 10 digits.'
  const a = Number(amount.replace(/,/g, ''))
  if (!amount.trim()) errors.amount = 'Enter the purchase amount.'
  else if (!Number.isFinite(a) || a < 1) errors.amount = 'Enter an amount of at least ₹1.'
  else if (a > 1_000_000) errors.amount = 'Enter an amount up to ₹10,00,000.'
  return errors
}

export default function Checkout({ cutoff, draft, setDraft }) {
  const { phone, amount, decision } = draft
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [arrived, setArrived] = useState(null)
  const resultRef = useRef(null)

  // on narrow screens the result sits below the form, so bring it into view
  useEffect(() => {
    if (!arrived || resultRef.current.getBoundingClientRect().top < window.innerHeight / 2) return
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
    resultRef.current.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' })
  }, [arrived])

  const set = (patch) => setDraft((d) => ({ ...d, ...patch }))

  const run = async (phoneValue, amountValue) => {
    const found = validate(phoneValue, amountValue)
    setErrors(found)
    if (found.phone || found.amount) {
      document.getElementById(found.phone ? 'phone' : 'amount').focus()
      return
    }
    setBusy(true)
    try {
      const result = await request('/score', {
        method: 'POST',
        body: {
          phone_number: phoneValue.trim(),
          purchase_amount: Number(amountValue.replace(/,/g, '')),
        },
      })
      set({ decision: result })
      setArrived(result.id)
    } catch (e) {
      setErrors({ form: e.message })
    }
    setBusy(false)
  }

  return (
    <div className="checkout">
      <form noValidate onSubmit={(e) => { e.preventDefault(); run(phone, amount) }}>
        <h1>Check a customer</h1>
        <div className="field">
          <label htmlFor="phone">Phone number</label>
          <input id="phone" type="tel" autoComplete="off" value={phone}
            aria-invalid={!!errors.phone} aria-describedby={errors.phone ? 'phone-error' : undefined}
            onChange={(e) => { set({ phone: e.target.value }); setErrors({ ...errors, phone: null }) }} />
          {errors.phone && <p className="field-error" id="phone-error">{errors.phone}</p>}
        </div>
        <div className="field">
          <label htmlFor="amount">Purchase amount</label>
          <div className="money"><span aria-hidden="true">₹</span>
            <input id="amount" inputMode="decimal" autoComplete="off" value={amount}
              aria-invalid={!!errors.amount} aria-describedby={errors.amount ? 'amount-error' : undefined}
              onChange={(e) => { set({ amount: e.target.value }); setErrors({ ...errors, amount: null }) }} />
          </div>
          {errors.amount && <p className="field-error" id="amount-error">{errors.amount}</p>}
        </div>
        <button className="primary" disabled={busy}>{busy ? 'Checking…' : 'Check credit'}</button>
        {errors.form && <p className="field-error" role="alert">{errors.form}</p>}

        <div className="samples">
          <p>Or try a sample customer</p>
          <div>
            {SAMPLES.map(([name, p, a]) => (
              <button key={p} type="button" className="quiet" disabled={busy}
                onClick={() => { set({ phone: p, amount: a }); run(p, a) }}>{name}</button>
            ))}
          </div>
        </div>
        <p className="muted disclosure">Demo data. Income, credit history and device signals are
          generated from the phone number. No credit bureau is contacted.</p>
      </form>

      <div ref={resultRef} className={`result${busy ? ' stale' : ''}`} aria-live="polite">
        {decision ? (
          <Slip key={decision.id} decision={decision} cutoff={cutoff}
            onAccepted={(loanId) => setDraft((d) => (d.decision?.id === decision.id
              ? { ...d, decision: { ...d.decision, loan_id: loanId } } : d))} />
        ) : (
          <div className="slip blank">
            <p>The decision, credit limit and repayment dates appear here.</p>
          </div>
        )}
      </div>
    </div>
  )
}
