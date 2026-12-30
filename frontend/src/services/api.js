import axios from 'axios'
import { watchAxios, isSessionRevoked, reportSessionRevoked } from './sessionRevoked'
import { errorCodeText } from '../utils/httpError'
import { importStreamErrorView } from '../utils/linkImport'
import i18n from '../i18n'
import { isSupportedLanguage } from '../i18n/languages'

const api = watchAxios(axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
}))

/**
 * `{ locale }` for AI-calling requests: the UI language's base code (zh-CN ->
 * zh), only when it is one the backend accepts, so an unsupported language
 * gets no field at all and the AI answers in English.
 */
export function localeField() {
  const base = String(i18n.language || '').split('-')[0].toLowerCase()
  return isSupportedLanguage(base) ? { locale: base } : {}
}

/**
 * The Error for an SSE worker's `__error` message ({message, code, status}):
 * the translated `error_code` when there is one (email_unverified,
 * ai_daily_quota, …), else the server's detail. A 401 session_revoked is
 * reported with the token the stream was opened with.
 */
export function workerError(data, token = null) {
  if (isSessionRevoked(data?.status, { error_code: data?.code })) reportSessionRevoked(token)
  return new Error(errorCodeText(data?.code) || data?.message || 'Request failed')
}

/**
 * Stream search results using a Web Worker so SSE parsing
 * happens off the main thread, keeping the UI smooth.
 * Returns a cleanup function that terminates the worker.
 */
export function streamSearch(searchData, onResult, onDone, onError, token = null, onInterrupted = null) {
  // Vite exposes workers via `new URL(..., import.meta.url)` + `{ type: 'module' }`
  const worker = new Worker(
    new URL('../workers/sseWorker.js', import.meta.url),
    { type: 'module' }
  )

  worker.onmessage = ({ data }) => {
    if (data.type === '__error') {
      onError(workerError(data, token))
      worker.terminate()
    } else if (data.type === '__interrupted') {
      // Stream severed before the server's `done` event — let the caller
      // retry; fall back to a normal completion if it can't.
      ;(onInterrupted || onDone)()
      worker.terminate()
    } else if (data.type === '__stream_end' || data.type === 'done') {
      onDone()
      worker.terminate()
    } else {
      // `agent_status` carries its fields on the event itself (agent, status
      // and, for the itinerary review, phase/round/max_rounds/high)
      onResult(data.type, data.type === 'agent_status' ? data : data.data, data.source)
    }
  }

  worker.onerror = (e) => {
    onError(new Error(e.message || 'Worker error'))
    worker.terminate()
  }

  worker.postMessage({
    url: '/api/search',
    headers: {
      'Content-Type': 'application/json',
      // Auth is optional on /api/search — when present, the backend injects
      // the user's learned Taste Graph profile into agent prompts.
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ ...searchData, ...localeField() }),
  })

  return () => worker.terminate()
}

export async function searchFlightsFiltered(searchData, filters, token = null) {
  const payload = {
    origin: searchData.origin,
    destination: searchData.destination,
    departure_date: searchData.departure_date,
    return_date: searchData.return_date || null,
    interests: searchData.interests || [],
    nationality: searchData.nationality || '',
    residence_permits: searchData.residence_permits || [],
    existing_visas: searchData.existing_visas || [],
    budget_usd: searchData.budget_usd || null,
    num_travelers: searchData.num_travelers || 1,
    ...filters,
    ...localeField(),
  }
  const res = await api.post('/flights/filtered', payload, token ? authHeaders(token) : undefined)
  return res.data
}

export async function searchHotelsFiltered(searchData, filters, token = null) {
  const payload = {
    origin: searchData.origin,
    destination: searchData.destination,
    departure_date: searchData.departure_date,
    return_date: searchData.return_date || null,
    interests: searchData.interests || [],
    nationality: searchData.nationality || '',
    residence_permits: searchData.residence_permits || [],
    existing_visas: searchData.existing_visas || [],
    budget_usd: searchData.budget_usd || null,
    num_travelers: searchData.num_travelers || 1,
    ...filters,
    ...localeField(),
  }
  const res = await api.post('/hotels/filtered', payload, token ? authHeaders(token) : undefined)
  return res.data
}

/**
 * Photos for cards without one (or whose photo didn't load): the image, or
 * null, per item in order. `failedUrls` are never answered again.
 */
export async function fetchItemImages({ section, destination, items, failedUrls = [] }, token = null) {
  const res = await api.post('/item-images', {
    section, destination, items, failed_urls: failedUrls,
  }, token ? authHeaders(token) : undefined)
  return Array.isArray(res.data?.images) ? res.data.images : []
}

export async function searchActivitiesFiltered(searchData, filters, token = null) {
  const payload = {
    origin: searchData.origin,
    destination: searchData.destination,
    departure_date: searchData.departure_date,
    return_date: searchData.return_date || null,
    interests: searchData.interests || [],
    nationality: searchData.nationality || '',
    residence_permits: searchData.residence_permits || [],
    existing_visas: searchData.existing_visas || [],
    budget_usd: searchData.budget_usd || null,
    num_travelers: searchData.num_travelers || 1,
    ...filters,
    ...localeField(),
  }
  const res = await api.post('/activities/filtered', payload, token ? authHeaders(token) : undefined)
  return res.data
}

/**
 * Cheapest live fare for departure dates ±3 days (same trip length).
 * Single-city trips only; needs a signed-in user.
 */
export async function fetchFareCalendar(searchData, token) {
  const res = await api.post('/flights/fare-calendar', searchData, token ? authHeaders(token) : undefined)
  return res.data
}

// One /health read per page load; a failed read is not cached so it can retry.
let capabilities = null

/** Server capability flags from /health: live fares, fare watch, email alerts. */
export function getCapabilities() {
  if (!capabilities) {
    capabilities = fetch('/health')
      .then(res => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then(data => ({
        serpapi: data?.serpapi_configured === true,
        fareWatch: data?.fare_watch_available === true,
        email: data?.email_alerts_available === true,
      }))
      .catch(() => {
        capabilities = null
        return { serpapi: false, fareWatch: false, email: false }
      })
  }
  return capabilities
}

/** Whether the backend has live flight data (SerpAPI) configured. */
export function getSerpapiConfigured() {
  return getCapabilities().then(c => c.serpapi)
}

export async function discoverDestinations(data, token = null) {
  const res = await api.post('/discover', { ...data, ...localeField() }, token ? authHeaders(token) : undefined)
  return res.data
}

/**
 * Honest, source-grounded info for a flight's layover airport (the Layover
 * Details modal). `body` is derived from the layover object the flight already
 * carries (airport_code required; airport_name/city/country/terminals/
 * layover_minutes/airline optional). Needs features.layover_details on the
 * backend; an older backend has no route, so the caller shows the honest error
 * state. Returns the contract shape or `{ error, error_code }`.
 */
export async function fetchLayoverDetails(body, token = null) {
  const res = await api.post('/layover/details', { ...body, ...localeField() }, token ? authHeaders(token) : undefined)
  return res.data
}

/**
 * Layover Optimizer ("Make the most of it"): a mini city plan for a long
 * layover. Like every AI route it needs the auth token when the backend runs
 * ALLOW_ANONYMOUS_AI=false (production) — so it goes through the shared `api`
 * client (token + locale), never a bare fetch. Returns the plan shape or
 * `{ error }`; a non-2xx (401 sign-in, 429 rate limit, …) throws an axios error
 * the caller turns into the modal's message via axiosErrorDetail.
 */
export async function fetchLayover(body, token = null) {
  const res = await api.post('/layover', { ...body, ...localeField() }, token ? authHeaders(token) : undefined)
  return res.data
}

const authHeaders = (token) => ({ headers: { Authorization: `Bearer ${token}` } })

export async function getRecentSearches(token) {
  const res = await api.get('/recent-searches', authHeaders(token))
  return res.data
}

export async function saveRecentSearch(token, search) {
  const res = await api.post('/recent-searches', search, authHeaders(token))
  return res.data
}

export async function deleteRecentSearch(token, id) {
  await api.delete(`/recent-searches/${encodeURIComponent(id)}`, authHeaders(token))
}

// Create (or reuse) a plan's public share link -> {share_token}
export async function sharePlan(token, planId) {
  const res = await api.post(`/plans/${planId}/share`, null, authHeaders(token))
  return res.data
}

// ── Sharing v2 (Phase 4; needs features.sharing >= 1) ───────────────────────

/** Create or update a share: {kind, plan_id?, options, locale?} -> {token, kind, url, card_url, options, created_at}. */
export async function createShare(token, body) {
  const res = await api.post('/shares', { ...body, ...localeField() }, authHeaders(token))
  return res.data
}

/** Collaborators on a saved plan → { owner, collaborators: [{username, role, invited_by, created_at, status}] };
 *  status 'pending' = invited, not accepted yet (only the owner sees those). */
export async function getPlanCollaborators(planId, token) {
  const res = await api.get(`/plans/${encodeURIComponent(planId)}/collaborators`, authHeaders(token))
  return res.data
}

/** Invite a user (by username) to edit or only view a plan (owner only). They join once they accept. */
export async function addPlanCollaborator(planId, username, token, role = 'editor') {
  const res = await api.post(`/plans/${encodeURIComponent(planId)}/collaborators`, { username, role }, authHeaders(token))
  return res.data
}

/** Let a collaborator edit (`editor`) or only view (`viewer`). Owner only. */
export async function setPlanCollaboratorRole(planId, username, role, token) {
  const res = await api.put(`/plans/${encodeURIComponent(planId)}/collaborators/${encodeURIComponent(username)}`, { role }, authHeaders(token))
  return res.data
}

/** Remove a collaborator (owner removes anyone; a collaborator can remove themselves).
 *  `share_link_replaced`: the plan's public link changed, the old one stopped working. */
export async function removePlanCollaborator(planId, username, token) {
  const res = await api.delete(`/plans/${encodeURIComponent(planId)}/collaborators/${encodeURIComponent(username)}`, authHeaders(token))
  return res?.data || {}
}

/** Plans other people asked the caller to co-edit → { invites: [{plan_id, plan_name, invited_by, created_at}] }. */
export async function getPlanInvites(token) {
  const res = await api.get('/plan-invites', authHeaders(token))
  return res.data
}

export async function acceptPlanInvite(planId, token) {
  await api.post(`/plan-invites/${encodeURIComponent(planId)}/accept`, null, authHeaders(token))
}

export async function declinePlanInvite(planId, token) {
  await api.delete(`/plan-invites/${encodeURIComponent(planId)}`, authHeaders(token))
}

// ── Live collaborative editing (features.collab_live / collab_voting) ────────

/**
 * Conflict-safe plan write. Pass `sections` (a partial, top-level-merged on the
 * server so two editors never clobber each other) or `selections` (the whole
 * blob, legacy), plus optional `name` and `base_version`. Resolves to
 * `{ ok, status, plan }`; on `409` `ok` is false and `plan` is the server's
 * current plan so the caller can rebase its local edits and retry.
 */
export async function savePlanCollab(token, planId, body) {
  const res = await api.put(`/plans/${encodeURIComponent(planId)}`, body, {
    ...authHeaders(token),
    validateStatus: (s) => (s >= 200 && s < 300) || s === 409,
  })
  if (res.status === 409) {
    const d = res.data?.detail || res.data
    return { ok: false, status: 409, plan: d?.plan || null }
  }
  return { ok: true, status: res.status, plan: res.data }
}

/** Keep the caller present on a shared plan (heartbeat) → `{ viewers: [...] }`. */
export async function sendPlanPresence(token, planId, editing = false) {
  const res = await api.post(`/plans/${encodeURIComponent(planId)}/presence`, { editing }, authHeaders(token))
  return res.data
}

/** Group-vote tallies + the caller's own votes → `{ tallies, mine }`. */
export async function getPlanVotes(token, planId) {
  const res = await api.get(`/plans/${encodeURIComponent(planId)}/votes`, authHeaders(token))
  return res.data
}

/** Cast (`vote` +1/-1) or clear (`0`) one vote on an item. */
export async function setPlanVote(token, planId, body) {
  const res = await api.put(`/plans/${encodeURIComponent(planId)}/votes`, body, authHeaders(token))
  return res.data
}

/**
 * Open a shared plan's live SSE stream. Calls `onEvent(obj)` for each event
 * (`hello`, `plan_updated`, `presence`, `votes_updated`). Uses fetch streaming
 * (not EventSource) so the auth header can be sent. Returns `stop()`.
 */
export function openPlanEvents(token, planId, { onEvent, onError } = {}) {
  const ctrl = new AbortController()
  ;(async () => {
    try {
      const res = await fetch(`/api/plans/${encodeURIComponent(planId)}/events`, {
        headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
        signal: ctrl.signal,
      })
      if (!res.ok || !res.body) { onError?.(new Error(`events ${res.status}`)); return }
      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let idx
        while ((idx = buf.indexOf('\n\n')) >= 0) {
          const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2)
          const line = chunk.split('\n').find((l) => l.startsWith('data:'))
          if (!line) continue
          const json = line.slice(5).trim()
          if (!json) continue
          try { onEvent?.(JSON.parse(json)) } catch { /* keepalive comment */ }
        }
      }
    } catch (e) {
      if (!ctrl.signal.aborted) onError?.(e)
    }
  })()
  return () => ctrl.abort()
}

/** Stop a legacy plan share: DELETE /plans/{id}/share (204). */
export async function unsharePlan(token, planId) {
  await api.delete(`/plans/${encodeURIComponent(planId)}/share`, authHeaders(token))
}

/** The caller's shares, newest first -> {shares: [...]}. */
export async function listShares(token) {
  const res = await api.get('/shares', authHeaders(token))
  return res.data
}

export async function revokeShare(token, shareToken) {
  await api.delete(`/shares/${encodeURIComponent(shareToken)}`, authHeaders(token))
}

/** Public read of a shared page (no auth), legacy and new tokens alike. */
export async function getSharedPage(shareToken) {
  const res = await api.get(`/share/${encodeURIComponent(shareToken)}`)
  return res.data
}

export default api

/** Per-destination lightweight summary for trip comparison. */
export async function compareDestination(request, token) {
  const res = await api.post('/compare/destination', { ...request, ...localeField() }, authHeaders(token))
  return res.data
}

// Re-run the Trip Health Check against the user's edited itinerary.
// Auth is optional on /api/stress-test.
export async function recheckStressTest(payload, token) {
  const res = await api.post('/stress-test', { ...payload, ...localeField() }, token ? authHeaders(token) : undefined)
  return res.data
}

// Plan from a link: read a link, pasted text or screenshots and return the
// places found (an ImportPreview). `signal` lets the traveller cancel.
// Non-stream fallback (features.import_stream absent): the plain POST has no
// keepalive, so a long call would hang — keep the 90s timeout here only.
export async function extractImport(body, token, signal) {
  const res = await api.post('/import/extract', body, { ...authHeaders(token), signal, timeout: 90000 })
  return res.data
}

/**
 * Stream an import over the generic SSE Web Worker (features.import_stream).
 * The ONLY path that carries full video understanding. Frames (spec §1):
 *   {type:"stage",stage}  → onStage(stage)   — unknown stages are tolerated
 *   {type:"preview",data} → onPreview(data)  — the ImportPreview JSON
 *   {type:"done"}         → clean end
 *   {type:"error",error,error_code} → onError({code,message,actions})
 * `error_code`s are identical to the non-stream `_fail` codes, so the caller
 * reuses the existing error cards. A pre-stream non-2xx (429/503/404…) and a
 * severed connection both surface through onError. Returns a stop() that
 * terminates the worker; `signal` aborts it too.
 */
export function streamImport(body, { onStage, onPreview, onError, signal, token = null } = {}) {
  const worker = new Worker(
    new URL('../workers/sseWorker.js', import.meta.url),
    { type: 'module' },
  )
  let settled = false
  let gotPreview = false
  const stop = () => { try { worker.terminate() } catch { /* already gone */ } }
  const finish = () => { if (!settled) { settled = true; stop() } }
  const fail = (view) => { if (settled) return; settled = true; stop(); onError?.(view) }

  worker.onmessage = ({ data }) => {
    if (settled) return
    switch (data.type) {
      case 'stage': onStage?.(data.stage); break
      case 'preview': gotPreview = true; onPreview?.(data.data); break
      case 'error': fail(importStreamErrorView(data.error_code, data.error)); break
      case 'done':
      case '__stream_end': finish(); break
      case '__interrupted':
        // Severed mid-run: if the preview already arrived we're done, else
        // let the traveller retry (honest, never a silent hang).
        if (gotPreview) finish()
        else fail(importStreamErrorView('interrupted'))
        break
      case '__error':
        // A failure before the stream opened. The worker reports {status, code,
        // detail} for a non-2xx response, or only {message} when `fetch` itself
        // threw (no status/code) — that's a connection failure, so show the
        // friendly network card, never a raw "Failed to fetch".
        if (data.status === 429) fail(importStreamErrorView('rate_limited', data.detail))
        else if (data.code || data.status) fail(importStreamErrorView(data.code, data.detail))
        else fail(importStreamErrorView('network'))
        break
      default: break
    }
  }
  worker.onerror = (e) => fail(importStreamErrorView('network', e?.message))

  if (signal) {
    if (signal.aborted) { finish(); return stop }
    signal.addEventListener('abort', finish, { once: true })
  }

  worker.postMessage({
    url: '/api/import/extract/stream',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ ...body, ...localeField() }),
  })
  return stop
}

// Import a booking: parse a confirmation (link, pasted text or screenshots)
// Place one "Couldn't place" spot in the town the traveller typed.
export async function resolveImportPlace(body, token) {
  const res = await api.post('/import/resolve-place', body, authHeaders(token))
  return res.data
}

// ── Fare watches + notifications ─────────────────────────────────────────────

export async function listFareWatches(token) {
  return (await api.get('/fare-watches', authHeaders(token))).data
}

/** The signed-in user's watch for this trip, or null (no live lookups). */
export async function matchFareWatch(trip, token) {
  return (await api.post('/fare-watches/match', trip, authHeaders(token))).data.watch
}

export async function createFareWatch(body, token) {
  return (await api.post('/fare-watches', body, authHeaders(token))).data
}

export async function updateFareWatch(id, changes, token) {
  return (await api.patch(`/fare-watches/${id}`, changes, authHeaders(token))).data
}

export async function deleteFareWatch(id, token) {
  await api.delete(`/fare-watches/${id}`, authHeaders(token))
}

export async function checkFareWatchNow(id, token) {
  return (await api.post(`/fare-watches/${id}/check`, null, authHeaders(token))).data
}

// ── Price watches (hotel / activity / trip) ──────────────────────────────────
// Bodies nest the kind's spec under its kind: { kind: 'hotel', hotel: {...} }
// (see utils/priceWatch.priceWatchBody). A 422 with data.code ===
// 'no_live_price' carries data.message, data.suggestions and data.estimate.

export async function listPriceWatches(token, kind = null) {
  const params = kind ? { kind } : undefined
  return (await api.get('/price-watches', { ...authHeaders(token), params })).data
}

// Item 6: batch code→{city,country} resolve (one call). Unknown codes omitted.
export async function resolveAirportCodes(codes) {
  const list = [...new Set((codes || []).filter(Boolean))]
  if (!list.length) return {}
  return (await api.get('/airports/resolve', { params: { codes: list.join(',') } })).data || {}
}

// Item 7: a catchy, code-free plan name from the backend (light AI with a
// deterministic fallback). Returns a string or null (caller keeps its local name).
export async function generatePlanNameRemote(body) {
  try {
    return (await api.post('/plan-name', body)).data?.name || null
  } catch {
    return null
  }
}

/** The signed-in user's watch for this subject, or null (no live lookups). */
export async function matchPriceWatch(body, token) {
  return (await api.post('/price-watches/match', body, authHeaders(token))).data.watch
}

export async function createPriceWatch(body, token) {
  return (await api.post('/price-watches', body, authHeaders(token))).data
}

export async function updatePriceWatch(id, changes, token) {
  return (await api.patch(`/price-watches/${id}`, changes, authHeaders(token))).data
}

export async function deletePriceWatch(id, token) {
  await api.delete(`/price-watches/${id}`, authHeaders(token))
}

export async function checkPriceWatchNow(id, token) {
  return (await api.post(`/price-watches/${id}/check`, null, authHeaders(token))).data
}

export async function getUnreadCount(token) {
  return (await api.get('/notifications/unread-count', authHeaders(token))).data.count
}

export async function listNotifications(token, { unreadOnly = false, limit = 10, offset = 0 } = {}) {
  const params = { unread_only: unreadOnly, limit, offset }
  return (await api.get('/notifications', { ...authHeaders(token), params })).data
}

/** Mark notifications read: `ids`, or every one when ids is 'all'. */
export async function markNotificationsRead(ids, token) {
  const body = ids === 'all' ? { all: true } : { ids }
  return (await api.post('/notifications/read', body, authHeaders(token))).data
}

/** `password` is needed to replace or remove a confirmed address (403 reauth_required). */
export async function updateAccountEmail(email, token, password) {
  return (await api.put('/auth/email', { email, ...(password ? { password } : {}) }, authHeaders(token))).data
}

/** Admin analytics: daily users/sessions/events, top events and screens (days 1-90). */
export async function getTelemetrySummary(days = 30, token) {
  return (await api.get('/admin/telemetry/summary', { ...authHeaders(token), params: { days } })).data
}

// ── Near me (v2) and "Search the web now" ───────────────────────────────────
// Both answers are live, grounded results for the signed-in user only: callers
// keep them in component state and never write them to storage or caches.

/** Places to see / eat / shop / stay around a point (Google Maps grounding).
 * `personalize` tunes to the user's tastes; `serendipity` favours hidden gems;
 * both on = a half-and-half split. Default off = most popular & trending. */
export async function fetchNearby({ lat, lng, language = 'en', personalize = false, serendipity = false }, token) {
  return (await api.post(
    '/nearby',
    { lat, lng, sections: true, language, personalize: !!personalize, serendipity: !!serendipity },
    authHeaders(token),
  )).data
}

/** One live web search for a watch the user owns (kind: flight | hotel | activity | trip). */
export async function liveCheckWatch(kind, watchId, token) {
  return (await api.post('/live-check', { kind, watch_id: watchId }, authHeaders(token))).data
}

// ── Trip carbon footprint (pure computation; needs features.carbon) ─────────

/** CO2e of a trip from a plan's selections or a search result summary
 * (body: utils/carbon.js). Anonymous-friendly; 404 on an older backend. */
export async function fetchTripCarbon(body) {
  return (await api.post('/carbon/trip', body)).data
}

// ── Tripadvisor ratings (live, on demand) ───────────────────────────────────
// Tripadvisor's terms forbid storing or caching its content: callers keep the
// answer in component state only (never in plans, shares, storage, telemetry
// or anything sent to the AI).

/** Top-rated attractions near `destination`: {status, items, attribution}. */
export async function fetchTripadvisorAttractions(destination, token) {
  return (await api.post('/tripadvisor/attractions', { destination }, authHeaders(token))).data
}

/** Admin: Tripadvisor billable entities used / cap (404 on an older backend). */
export async function getTripadvisorBudget(token) {
  return (await api.get('/admin/tripadvisor/budget', authHeaders(token))).data
}

// Sign-in providers the backend has configured. Any failure (404 on an older
// backend, network, 5xx) means "none configured": never throws to the UI.
export async function getAuthProviders() {
  try {
    const list = (await api.get('/auth/providers')).data?.providers
    return Array.isArray(list) ? list : []
  } catch {
    return []
  }
}
