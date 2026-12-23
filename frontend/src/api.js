import { useCallback, useEffect, useRef, useState } from 'react'

// The API serves the built app itself, so production uses the same origin.
export const API = import.meta.env.VITE_API_URL
  ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')

const KEY = 'bnpl-access-key'
export const saveKey = (key) => sessionStorage.setItem(KEY, key)

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

function describe(detail, status) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg.replace(/^Value error, /, '')
  return `The scoring API returned an error (${status}).`
}

export async function request(path, { method = 'GET', body } = {}) {
  const headers = {}
  const key = sessionStorage.getItem(KEY)
  if (key) headers['X-API-Key'] = key
  if (body) headers['Content-Type'] = 'application/json'
  let res
  try {
    res = await fetch(API + path, { method, headers, body: body && JSON.stringify(body) })
  } catch {
    throw new ApiError('Cannot reach the scoring API. Check that it is running, then try again.', 0)
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401) window.dispatchEvent(new Event('need-key'))
    throw new ApiError(describe(data?.detail, res.status), res.status)
  }
  return data
}

/** Load a path, keep the last good data while reloading, optionally poll. */
export function useApi(path, { every = 0 } = {}) {
  const [state, setState] = useState({ data: null, error: null, path: null })
  const latest = useRef(null)

  const reload = useCallback(async () => {
    const id = {}
    latest.current = id
    try {
      const data = await request(path)
      if (id === latest.current) setState({ data, error: null, path })
    } catch (error) {
      if (id === latest.current) setState((s) => ({ ...s, error, path }))
    }
  }, [path])

  useEffect(() => {
    reload()
    const timer = every && setInterval(() => { if (!document.hidden) reload() }, every)
    return () => {
      latest.current = null // drop any response still in flight
      if (timer) clearInterval(timer)
    }
  }, [reload, every])

  return { data: state.data, error: state.error, stale: state.path !== path, reload }
}
