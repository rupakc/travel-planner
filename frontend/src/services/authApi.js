import axios from 'axios'
import { watchAxios } from './sessionRevoked'
import { localeField } from './api'
import { unwrap } from './apiError'

const http = watchAxios(axios.create({ baseURL: '/api', headers: { 'Content-Type': 'application/json' } }))
const bearer = (token) => ({ headers: { Authorization: `Bearer ${token}` } })
const base = () => ({ client: 'web', ...localeField() })

export const signup = (body) => unwrap(http.post('/auth/signup', { ...body, ...base() }))
export const resendVerification = (email) =>
  unwrap(http.post('/auth/verify-email/resend', { email, ...base() }))
// `session` (when signed in) or `password` shows whose account the link confirms;
// in the browser that signed up a cookie does.
export const verifyEmail = (token, { password, session } = {}) =>
  unwrap(http.post('/auth/verify-email', { token, ...(password ? { password } : {}), ...base() },
    session ? bearer(session) : undefined))
export const requestPasswordReset = (email) =>
  unwrap(http.post('/auth/password-reset/request', { email, ...base() }))
export const confirmPasswordReset = (token, newPassword) =>
  unwrap(http.post('/auth/password-reset/confirm', { token, new_password: newPassword, ...base() }))
// The tp_oauth binding cookie is same-origin: sent with the request.
export const exchangeOAuthCode = (code) =>
  unwrap(http.post('/auth/oauth/exchange', { code, ...base() }, { withCredentials: true }))
export const completeOAuthSignup = (body) =>
  unwrap(http.post('/auth/oauth/complete', { ...body, ...base() }))
export const getLinkStartUrl = (token, provider, password) =>
  unwrap(http.post('/auth/oauth/link-ticket', { provider, ...(password ? { password } : {}), ...base() }, bearer(token)))
/** Ends this browser's session on the server. Best effort: signing out here never waits for it. */
export function endSession(token) {
  try {
    fetch('/api/auth/logout', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, keepalive: true })
      ?.catch?.(() => {})
  } catch { /* offline */ }
}
export const logoutAll = (token) => unwrap(http.post('/auth/logout-all', {}, bearer(token)))
export const changePasswordV2 = (token, current, next) =>
  unwrap(http.post('/auth/change-password',
    { current_password: current, new_password: next, ...base() }, bearer(token)))
// Live refresh-token families (mobile sign-ins). Additive endpoints: an older
// backend answers 404/405, which callers treat as "no list".
export const listSessions = (token) => unwrap(http.get('/auth/sessions', bearer(token)))
export const revokeSession = (token, id) =>
  unwrap(http.delete(`/auth/sessions/${encodeURIComponent(id)}`, bearer(token)))
