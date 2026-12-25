import { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react'
import { onSessionRevoked } from '../services/sessionRevoked'
import { loadClientConfig } from '../hooks/useClientConfig'
import { clearUser } from '../offline/packStore'
import { clearOutbox, startAutoFlush } from '../offline/outbox'
import { disableOffline } from '../offline/registerSW'
import { endSession } from '../services/authApi'
import { clearTabData, clearUserData, clearUserMemory, dataOwner, setDataOwner } from '../utils/userData'

const AuthContext = createContext(null)

const telemetry = (fn) => { import('../telemetry/client').then(fn).catch(() => {}) }

const readStoredToken = () => { try { return localStorage.getItem('tp_token') } catch { return null } }
const writeStoredToken = (value) => {
  try { if (value) localStorage.setItem('tp_token', value); else localStorage.removeItem('tp_token') } catch { /* private mode */ }
}
// Removes the stored token only while it is still `value`: another tab may
// have stored a fresh token meanwhile, and that one must survive.
const dropStoredToken = (value) => { if (value && readStoredToken() === value) writeStoredToken(null) }

// The signed-in user's basics, kept so the app can open offline (airplane
// mode, a reload of a saved trip): {id, username, display_name, is_admin}.
// Written on every successful load, removed on sign-out.
const USER_CACHE_KEY = 'tp_user_cache'

// The token's claims (uid: user id, sub: username), unverified: only used to
// tell whose token this is on this device.
export function tokenClaims(tok) {
  try {
    const part = String(tok || '').split('.')[1]
    if (!part) return {}
    const json = atob(part.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(part.length / 4) * 4, '='))
    const claims = JSON.parse(json)
    return claims && typeof claims === 'object' ? claims : {}
  } catch { return {} }
}

const writeUserCache = (u) => {
  try {
    if (u && u.id !== null && u.id !== undefined && !u.requires_password_change) {
      localStorage.setItem(USER_CACHE_KEY, JSON.stringify({
        id: u.id, username: u.username, display_name: u.display_name ?? null, is_admin: !!u.is_admin,
      }))
    } else {
      localStorage.removeItem(USER_CACHE_KEY)
    }
  } catch { /* private mode */ }
}
const removeUserCache = () => { try { localStorage.removeItem(USER_CACHE_KEY) } catch { /* private mode */ } }

// The cached user when it belongs to `tok` (its uid/sub claims match), else null.
function readUserCache(tok) {
  try {
    const u = JSON.parse(localStorage.getItem(USER_CACHE_KEY) || 'null')
    if (!u || typeof u !== 'object' || u.id === null || u.id === undefined || !u.username) return null
    const { uid, sub } = tokenClaims(tok)
    if (uid !== undefined && uid !== null && String(uid) !== String(u.id)) return null
    if (sub && sub !== u.username) return null
    return { id: u.id, username: u.username, display_name: u.display_name ?? null, is_admin: !!u.is_admin }
  } catch { return null }
}

// Deletes everything this browser keeps about a person: stored and cached
// values, offline packs and queued writes.
function deleteUserData(userId) {
  clearUserData()
  if (userId === null || userId === undefined) return Promise.resolve()
  return Promise.all([clearUser(userId), clearOutbox(userId)]).then(() => {}, () => {})
}

// features.offline_pack false (the kill switch) unregisters the service worker
// and deletes the offline caches and packs: once per page load.
let offlineKillChecked = false

export function AuthProvider({ children }) {
  const [user, setUser]   = useState(null)
  const [token, setTokenState] = useState(readStoredToken)
  const [preferences, setPreferences] = useState(null)
  const [loading, setLoading] = useState(true)
  // Why the user was signed out without asking ('session_revoked'), for the login page.
  const [signOutReason, setSignOutReason] = useState(null)
  // /auth/me could not be reached (no network): the session is kept, the user
  // comes from tp_user_cache, and it is checked again on `online`.
  const [offline, setOffline] = useState(false)
  const userRef = useRef(null)
  userRef.current = user
  // The token this tab uses right now (synchronously, for listeners), and an
  // epoch that every sign-in / sign-out bumps so a late answer for an older
  // session can't overwrite a newer one.
  const tokenRef = useRef(token)
  const epoch = useRef(0)
  const setToken = useCallback((value) => { tokenRef.current = value; setTokenState(value) }, [])

  // The one way out of a session, whatever ended it: nothing of the person
  // stays in memory, and with `forget` nothing stays in the browser either.
  // An expired session keeps the stored data (chat, offline packs) for the same
  // person's next sign-in; `takeOver` deletes it if somebody else comes first.
  const endLocalSession = useCallback(({ forget, reason = null }) => {
    const uid = userRef.current?.id ?? tokenClaims(tokenRef.current).uid
    epoch.current += 1
    userRef.current = null
    setToken(null)
    setUser(null)
    setPreferences(null)
    setOffline(false)
    setLoading(false)
    setSignOutReason(reason)
    if (forget) return deleteUserData(uid)
    clearUserMemory()
    removeUserCache()
    return Promise.resolve()
  }, [setToken])

  // Called with every session that starts here: another person's data goes
  // first. At a `signIn`, data without a known owner counts as another's.
  const takeOver = useCallback((uid, { signIn = false } = {}) => {
    if (uid === null || uid === undefined) return
    const before = dataOwner() ?? userRef.current?.id ?? null
    if (before === null ? signIn : String(before) !== String(uid)) {
      setPreferences(null)
      deleteUserData(before)
    }
    setDataOwner(uid)
  }, [])

  // Loads the user (and preferences) for `tok`. When /auth/me never answers
  // (offline) the session is kept: the token stays and the user comes from
  // tp_user_cache. Any HTTP failure (401, 403, …) signs this tab out without
  // deleting a token another tab stored.
  const loadSession = useCallback((tok) => {
    const mine = ++epoch.current
    let answered = false
    let revoked = false
    return fetch('/api/auth/me', { headers: { Authorization: `Bearer ${tok}` } })
      .then(async r => {
        answered = true
        if (r.ok) return r.json()
        const body = r.status === 401 ? await r.json().catch(() => ({})) : {}
        revoked = body?.error_code === 'session_revoked'
        return Promise.reject()
      })
      .then(u => {
        if (epoch.current !== mine) return
        takeOver(u.id)
        setUser(u)
        setOffline(false)
        writeUserCache(u)
        if (u.requires_password_change) return
        // A failed preferences load never ends the session.
        return fetch('/api/preferences', { headers: { Authorization: `Bearer ${tok}` } })
          .then(r => r.ok ? r.json() : null)
          .then(p => { if (p && epoch.current === mine) setPreferences(p) })
          .catch(() => {})
      })
      .catch(() => {
        if (epoch.current !== mine) return
        if (!answered) {
          const cached = readUserCache(tok)
          setUser(current => current || cached)
          setOffline(true)
          return
        }
        dropStoredToken(tok)
        endLocalSession({ forget: revoked, reason: revoked ? 'session_revoked' : null })
      })
  }, [endLocalSession, takeOver])

  // A token another tab stored becomes this tab's. Another person's page must
  // not stay up meanwhile, so it is taken down until their account is loaded.
  const adoptToken = useCallback((stored) => {
    const { uid } = tokenClaims(stored)
    const current = userRef.current
    const samePerson = current && uid !== undefined && String(uid) === String(current.id)
    if (current && !samePerson) {
      clearTabData()
      userRef.current = null
      setUser(null)
      setPreferences(null)
    }
    if (!samePerson) setLoading(true)
    setToken(stored)
    setSignOutReason(null)
    const pending = loadSession(stored)
    const mine = epoch.current
    pending.finally(() => { if (epoch.current === mine) setLoading(false) })
  }, [loadSession, setToken])

  // All tabs follow the stored token: signing out in one signs out the others.
  useEffect(() => {
    const onStorage = (e) => {
      if (e.key !== null && e.key !== 'tp_token') return // null: storage was cleared
      const stored = readStoredToken()
      if (stored === tokenRef.current) return
      if (stored) adoptToken(stored)
      // The tab that signed out has removed the owner; an expired session keeps it.
      else if (tokenRef.current) endLocalSession({ forget: dataOwner() === null })
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [adoptToken, endLocalSession])

  // While offline, check the session again as soon as the network is back
  // (`online`), or when the tab is shown again: the server may have been the
  // one unreachable (a reboot window) while the device stayed online.
  useEffect(() => {
    if (!offline) return undefined
    const recheck = () => { const tok = tokenRef.current; if (tok) loadSession(tok) }
    const onVisible = () => { if (document.visibilityState === 'visible') recheck() }
    window.addEventListener('online', recheck)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.removeEventListener('online', recheck)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [offline, loadSession])

  // The offline kill switch (features.offline_pack false in /config).
  useEffect(() => {
    let live = true
    loadClientConfig().then((config) => {
      if (!live || offlineKillChecked || config?.features?.offline_pack !== false) return
      offlineKillChecked = true
      disableOffline().catch(() => {})
    }).catch(() => {})
    return () => { live = false }
  }, [])

  // Queued offline writes go out on `online` and every minute while queued.
  const userId = user?.id
  useEffect(() => {
    if (userId === null || userId === undefined) return undefined
    return startAutoFlush(() => tokenRef.current, () => userRef.current?.id)
  }, [userId])

  useEffect(() => {
    if (!token) { setLoading(false); return }
    // Only the latest attempt ends loading: StrictMode runs this twice, and the
    // superseded first run must not report "loaded, nobody signed in".
    const pending = loadSession(token)
    const mine = epoch.current
    pending.finally(() => { if (epoch.current === mine) setLoading(false) })
  }, []) // only on mount

  // A request answered 401 session_revoked (password reset, "sign out
  // everywhere" or a password change elsewhere). Only this tab's own token
  // counts: a late answer for an older token is ignored. When another tab has
  // meanwhile stored a different token (it reset or changed the password),
  // this tab adopts it; otherwise it signs out and says why.
  useEffect(() => onSessionRevoked((used) => {
    const current = tokenRef.current
    if (!current || (used && used !== current)) return
    const stored = readStoredToken()
    if (stored && stored !== current) {
      adoptToken(stored)
      return
    }
    dropStoredToken(current)
    endLocalSession({ forget: true, reason: 'session_revoked' })
  }), [adoptToken, endLocalSession])

  // Adopts a Session ({access_token, user}): stores the token, sets the user,
  // loads preferences. Used by login and every sign-up / OAuth / reset flow.
  const applySession = useCallback(async (session) => {
    const accessToken = session.access_token
    const mine = ++epoch.current
    takeOver(session.user?.id ?? tokenClaims(accessToken).uid, { signIn: true })
    writeStoredToken(accessToken)
    setToken(accessToken)
    setUser(session.user)
    setOffline(false)
    writeUserCache(session.user)
    setLoading(false)
    setSignOutReason(null)
    if (!session.user?.requires_password_change) {
      try {
        const prefsRes = await fetch('/api/preferences', { headers: { Authorization: `Bearer ${accessToken}` } })
        const prefs = prefsRes.ok ? await prefsRes.json() : null
        if (prefs && epoch.current === mine) setPreferences(prefs)
      } catch {}
    }
    telemetry((m) => m.setUserPresent(true))
    return session.user
  }, [setToken, takeOver])

  const login = async (username, password) => {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      const failure = new Error(err.detail || 'Login failed')
      // Structured fields (e.g. account_pending + email_hint) for the login page.
      failure.code = err.error_code || null
      failure.extra = err
      throw failure
    }
    return applySession(await res.json())
  }

  const refreshUser = useCallback(async () => {
    if (!token) return
    try {
      const r = await fetch('/api/auth/me', { headers: { Authorization: `Bearer ${token}` } })
      if (r.ok) {
        const u = await r.json()
        if (tokenRef.current !== token) return // signed out, or another account, meanwhile
        setUser(u)
        writeUserCache(u)
      }
    } catch {}
  }, [token])

  const updateTokenAfterPasswordChange = (newToken) => {
    epoch.current += 1
    writeStoredToken(newToken)
    setToken(newToken)
    const current = userRef.current
    const next = current ? { ...current, requires_password_change: false } : current
    userRef.current = next
    setUser(next)
    writeUserCache(next)
  }

  // `res`: the PUT /auth/email answer (an older backend sends only the email).
  const setUserEmail = (email, res) => setUser(u => (u
    ? { ...u, email, email_verified: res?.email_verified ?? u.email_verified, pending_email: res?.pending_email ?? null }
    : u))

  // Signs out here, in every other tab and on the server, and deletes what this
  // browser keeps about the person (resolves when it is gone). `ended`: the
  // server has ended the session already.
  const logout = ({ ended = false } = {}) => {
    if (tokenRef.current && ended !== true) endSession(tokenRef.current)
    writeStoredToken(null)
    return endLocalSession({ forget: true })
  }

  const refreshPreferences = useCallback(() => {
    if (!token) return Promise.resolve()
    return fetch('/api/preferences', { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.ok ? r.json() : null)
      .then(p => { if (p && tokenRef.current === token) setPreferences(p) })
  }, [token])

  const updatePreferences = useCallback((prefs) => {
    if (!token) return Promise.resolve()
    return fetch('/api/preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(prefs),
    })
      .then(r => r.ok ? r.json() : null)
      .then(p => { if (p && tokenRef.current === token) setPreferences(p) })
  }, [token])

  return (
    <AuthContext.Provider value={{
      user,
      token,
      login,
      applySession,
      refreshUser,
      accountVerified: user?.account_verified !== false,
      logout,
      signOutReason,
      offline,
      loading,
      isAuthenticated: !!user,
      isAdmin: !!user?.is_admin,
      requiresPasswordChange: !!user?.requires_password_change,
      updateTokenAfterPasswordChange,
      setUserEmail,
      preferences,
      refreshPreferences,
      updatePreferences,
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}

/** Auth state when present, else {} (components that may render outside the
 * provider, e.g. in isolated tests, and simply hide signed-in features). */
export const useOptionalAuth = () => useContext(AuthContext) || {}
