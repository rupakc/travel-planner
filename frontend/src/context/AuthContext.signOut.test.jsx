// @vitest-environment jsdom
// Signing out, in this tab or another one, leaves nothing of the person behind.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AuthProvider, useAuth } from './AuthContext'
import { onUserDataCleared } from '../utils/userData'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const jwt = (uid) => `h.${btoa(JSON.stringify({ uid, sub: `user${uid}` }))}.s`
const user = (id) => ({ id, username: `user${id}`, is_admin: false })
const session = (id) => ({ access_token: jwt(id), user: user(id) })

let auth, root, calls, prefs
function Probe() { auth = useAuth(); return null }
const cleared = vi.fn()
onUserDataCleared(cleared)

const mount = async () => {
  root = createRoot(document.createElement('div'))
  await act(async () => { root.render(<AuthProvider><Probe /></AuthProvider>) })
}
const signIn = (id) => act(async () => { await auth.applySession(session(id)) })
// What another tab did, as this tab's browser reports it.
const otherTab = (token) => act(async () => {
  if (token) localStorage.setItem('tp_token', token)
  else localStorage.removeItem('tp_token')
  window.dispatchEvent(new StorageEvent('storage', { key: 'tp_token', newValue: token }))
})
const PERSONAL = {
  chat_history_user1: '{}', packing_checked: '{}', packing_removed: '{}', tp_quiz_1: '{}',
  tp_home_airport_1: 'OSL', tp_carbon_diet: 'vegan', 'tp_drop_seen:1': '[]', tp_added_later: 'x',
}
const DEVICE = { tp_theme: 'dark', tp_lang: 'de', tp_consent: 'denied' }
const fill = () => {
  for (const [k, v] of Object.entries({ ...PERSONAL, ...DEVICE })) localStorage.setItem(k, v)
  sessionStorage.setItem('tp_exp_pending:1:2', '[]')
}
const kept = () => Object.keys(PERSONAL).filter((k) => localStorage.getItem(k) !== null)

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  cleared.mockClear()
  calls = []
  prefs = { nationality: 'Norwegian' }
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const token = init.headers?.Authorization?.slice(7)
    calls.push([init.method || 'GET', url, token])
    if (url === '/api/auth/me') {
      const { uid } = JSON.parse(atob(token.split('.')[1]))
      return { ok: true, status: 200, json: async () => user(uid) }
    }
    return { ok: true, status: 200, json: async () => prefs }
  }))
})
afterEach(() => { act(() => root.unmount()) })

describe('signing out', () => {
  it('ends the session on the server and deletes everything but the device settings', async () => {
    await mount()
    await signIn(1)
    expect(auth.preferences).toEqual(prefs)
    fill()
    await act(async () => { await auth.logout() })
    expect(calls).toContainEqual(['POST', '/api/auth/logout', jwt(1)])
    expect([auth.user, auth.token, auth.preferences]).toEqual([null, null, null])
    expect(kept()).toEqual([])
    expect(sessionStorage.length).toBe(0)
    expect(cleared).toHaveBeenCalled()
    for (const [k, v] of Object.entries(DEVICE)) expect(localStorage.getItem(k)).toBe(v)
  })

  it('does not end a session the server has ended', async () => {
    await mount()
    await signIn(1)
    await act(async () => { await auth.logout({ ended: true }) })
    expect(calls.some(([, url]) => url === '/api/auth/logout')).toBe(false)
  })

  it('ignores answers that arrive afterwards', async () => {
    await mount()
    await signIn(1)
    const answers = []
    fetch.mockImplementation(() => new Promise((resolve) => { answers.push(resolve) }))
    let late
    act(() => { late = [auth.refreshUser(), auth.refreshPreferences(), auth.updatePreferences({})] })
    fetch.mockResolvedValue({ ok: true, json: async () => ({}) })
    await act(async () => { await auth.logout() })
    await act(async () => {
      answers.forEach((resolve) => resolve({ ok: true, json: async () => user(1) }))
      await Promise.all(late)
    })
    expect([auth.user, auth.preferences]).toEqual([null, null])
    expect(localStorage.getItem('tp_user_cache')).toBeNull()
  })
})

describe('other tabs', () => {
  it('signs out here too', async () => {
    await mount()
    await signIn(1)
    fill()
    localStorage.removeItem('tp_data_owner') // a deliberate sign-out removes it
    await otherTab(null)
    expect([auth.user, auth.token, auth.preferences]).toEqual([null, null, null])
    expect(kept()).toEqual([])
    expect(sessionStorage.length).toBe(0)
  })

  it('keeps the stored data when the session only expired', async () => {
    await mount()
    await signIn(1)
    fill()
    await otherTab(null)
    expect(auth.user).toBeNull()
    expect(kept()).toHaveLength(Object.keys(PERSONAL).length)
  })

  it('shows the account another tab signed in to', async () => {
    await mount()
    await signIn(1)
    sessionStorage.setItem('tp_exp_pending:1:2', '[]')
    prefs = null // the new account has none yet
    localStorage.setItem('tp_data_owner', '2')
    await otherTab(jwt(2))
    expect([auth.user.id, auth.token, auth.preferences, auth.loading]).toEqual([2, jwt(2), null, false])
    expect(sessionStorage.length).toBe(0)
  })
})

describe('the next person', () => {
  it('finds nothing of someone whose session expired', async () => {
    await mount()
    await signIn(1)
    fill()
    fetch.mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({}) })
    act(() => root.unmount())
    await mount()
    expect(auth.user).toBeNull()
    expect(kept()).toHaveLength(Object.keys(PERSONAL).length)
    await signIn(2)
    expect(kept()).toEqual([])
    expect(auth.user.id).toBe(2)
  })

  it('and the same person gets it back', async () => {
    await mount()
    await signIn(1)
    fill()
    await otherTab(null)
    await signIn(1)
    expect(kept()).toHaveLength(Object.keys(PERSONAL).length)
  })
})

