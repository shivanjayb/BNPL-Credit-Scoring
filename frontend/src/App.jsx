import { Suspense, lazy, useEffect, useState } from 'react'
import { saveKey, useApi } from './api.js'
import Checkout from './pages/Checkout.jsx'
import Decisions, { DecisionDetail } from './pages/Decisions.jsx'
import Repayments from './pages/Repayments.jsx'
import { Loading, Problem } from './ui.jsx'

// the chart library is most of the bundle, so load it only where it is used
const Insights = lazy(() => import('./pages/Insights.jsx'))
const Model = lazy(() => import('./pages/Model.jsx'))

const NAV = [
  ['', 'Checkout', 'M4 7h16v11H4zM4 11h16'],
  ['decisions', 'Decisions', 'M5 6h14M5 12h14M5 18h9'],
  ['repayments', 'Repayments', 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4'],
  ['insights', 'Insights', 'M5 20V11M12 20V4M19 20v-6'],
  ['model', 'Model', 'M4 19c4 0 5-14 16-14M4 5v14h16'],
]

function useRoute() {
  const read = () => window.location.hash.replace(/^#\/?/, '').split('/')
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const onChange = () => { setRoute(read()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}

function DemoNotice() {
  return (
    <p className="demo" role="note"><b>Demo only.</b> Customer histories are made up and no money
      moves. Do not enter a real customer's phone number.</p>
  )
}

function KeyPrompt({ onSaved }) {
  return (
    <main className="gate">
      <form onSubmit={(e) => {
        e.preventDefault()
        const key = new FormData(e.currentTarget).get('key').trim()
        if (key) { saveKey(key); onSaved() }
      }}>
        <DemoNotice />
        <h1>Enter your access key</h1>
        <p className="muted">This API is protected. The key was missing or not accepted.</p>
        <div className="field">
          <label htmlFor="key">Access key</label>
          <input id="key" name="key" type="password" autoComplete="current-password" autoFocus />
        </div>
        <button className="primary">Continue</button>
      </form>
    </main>
  )
}

function Pages({ page, id, draft, setDraft }) {
  const policy = useApi('/policy')
  if (!policy.data) {
    return policy.error ? <Problem error={policy.error} retry={policy.reload} /> : <Loading />
  }
  const cutoff = policy.data.score_cutoff
  switch (page) {
    case '': return <Checkout cutoff={cutoff} draft={draft} setDraft={setDraft} />
    case 'decisions': return id
      ? <DecisionDetail key={id} id={id} cutoff={cutoff} /> : <Decisions />
    case 'repayments': return <Repayments />
    case 'insights': return <Insights cutoff={cutoff} />
    case 'model': return <Model />
    default: return <div className="empty"><p>This page does not exist.</p><a href="#/">Go to checkout</a></div>
  }
}

export default function App() {
  const [page, id] = useRoute()
  const [needKey, setNeedKey] = useState(false)
  // kept here so a result survives switching tabs
  const [draft, setDraft] = useState({ phone: '', amount: '', decision: null })

  useEffect(() => {
    const ask = () => setNeedKey(true)
    window.addEventListener('need-key', ask)
    return () => window.removeEventListener('need-key', ask)
  }, [])

  useEffect(() => {
    const name = NAV.find(([p]) => p === page)?.[1]
    document.title = name ? `${name} | BNPL Credit Scoring demo` : 'BNPL Credit Scoring demo'
  }, [page])

  if (needKey) return <KeyPrompt onSaved={() => setNeedKey(false)} />
  return (
    <div className="shell">
      <a className="skip" href="#main" onClick={(e) => {
        e.preventDefault()
        document.getElementById('main').focus()
      }}>Skip to content</a>
      <nav className="rail" aria-label="Main">
        <a className="brand" href="#/"><img src="/favicon.svg" alt="" width="28" height="28" />BNPL Credit</a>
        <ul>
          {NAV.map(([path, name, icon]) => (
            <li key={name}><a href={`#/${path}`} aria-current={page === path ? 'page' : undefined}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d={icon} /></svg>{name}</a></li>
          ))}
        </ul>
      </nav>
      <div>
        <DemoNotice />
        <main id="main" tabIndex={-1}>
          <Suspense fallback={<Loading />}>
            <Pages page={page} id={id} draft={draft} setDraft={setDraft} />
          </Suspense>
        </main>
      </div>
    </div>
  )
}
