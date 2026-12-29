import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'

describe('getSerpapiConfigured', () => {
  let fetchMock

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads /health once and caches the answer', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ status: 'ok', serpapi_configured: true }) })
    const { getSerpapiConfigured } = await import('./api')
    expect(await getSerpapiConfigured()).toBe(true)
    expect(await getSerpapiConfigured()).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledWith('/health')
  })

  it('treats a missing flag as not configured', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ status: 'ok' }) })
    const { getSerpapiConfigured } = await import('./api')
    expect(await getSerpapiConfigured()).toBe(false)
  })

  it('answers false on failure and asks again next time', async () => {
    fetchMock
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({ ok: false, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ serpapi_configured: true }) })
    const { getSerpapiConfigured } = await import('./api')
    expect(await getSerpapiConfigured()).toBe(false)
    expect(await getSerpapiConfigured()).toBe(false)
    expect(await getSerpapiConfigured()).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('exposes fare watch and email capabilities from the same read', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ serpapi_configured: true, fare_watch_available: true, email_alerts_available: false }) })
    const { getCapabilities, getSerpapiConfigured } = await import('./api')
    expect(await getCapabilities()).toEqual({ serpapi: true, fareWatch: true, email: false })
    expect(await getSerpapiConfigured()).toBe(true)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

describe('localeField', () => {
  afterEach(() => vi.resetModules())

  const withLanguage = async (lng) => {
    vi.resetModules()
    const { default: i18n } = await import('../i18n')
    await i18n.changeLanguage(lng)
    return (await import('./api')).localeField()
  }

  it('sends the base code of a supported language', async () => {
    expect(await withLanguage('de')).toEqual({ locale: 'de' })
    expect(await withLanguage('zh-CN')).toEqual({ locale: 'zh' })
  })

  it('sends English too, and English for an unsupported language (i18n falls back)', async () => {
    expect(await withLanguage('en')).toEqual({ locale: 'en' })
    expect(await withLanguage('ja')).toEqual({ locale: 'en' })
  })
})

describe('recheckStressTest', () => {
  afterEach(() => vi.resetModules())

  it('sends the UI language as locale', async () => {
    vi.resetModules()
    const { default: i18n } = await import('../i18n')
    await i18n.changeLanguage('fr')
    const mod = await import('./api')
    const post = vi.spyOn(mod.default, 'post').mockResolvedValue({ data: { ok: 1 } })
    await mod.recheckStressTest({ itinerary: { days: [] } }, null)
    expect(post).toHaveBeenCalledWith('/stress-test', { itinerary: { days: [] }, locale: 'fr' }, undefined)
  })
})

describe('AI calls attach the auth token (ALLOW_ANONYMOUS_AI=false requires sign-in)', () => {
  afterEach(() => vi.resetModules())

  const authArg = { headers: { Authorization: 'Bearer tok-123' } }
  const sd = { origin: 'NYC', destination: 'Lisbon', departure_date: '2026-04-01' }

  it('discoverDestinations ("Surprise me") sends the token, and undefined when anonymous', async () => {
    const mod = await import('./api')
    const post = vi.spyOn(mod.default, 'post').mockResolvedValue({ data: { destinations: [] } })
    await mod.discoverDestinations({ origin: 'NYC' }, 'tok-123')
    expect(post.mock.calls[0][0]).toBe('/discover')
    expect(post.mock.calls[0][2]).toEqual(authArg)
    await mod.discoverDestinations({ origin: 'NYC' })
    expect(post.mock.calls[1][2]).toBeUndefined()
  })

  it('the filtered re-queries send the token, else undefined', async () => {
    const mod = await import('./api')
    const post = vi.spyOn(mod.default, 'post').mockResolvedValue({ data: {} })
    await mod.searchFlightsFiltered(sd, { max_price: 500 }, 'tok-123')
    await mod.searchHotelsFiltered(sd, {}, 'tok-123')
    await mod.searchActivitiesFiltered(sd, {}, 'tok-123')
    expect(post.mock.calls.map((c) => c[0])).toEqual(['/flights/filtered', '/hotels/filtered', '/activities/filtered'])
    for (const c of post.mock.calls) expect(c[2]).toEqual(authArg)
    await mod.searchFlightsFiltered(sd, {})
    expect(post.mock.calls[3][2]).toBeUndefined()
  })

  // Regression: the Layover Optimizer ("Make the most of it") used to POST with a
  // bare fetch and no Authorization header, so in production (ALLOW_ANONYMOUS_AI
  // =false) every click answered 401 "Please sign in to use the AI planner." It
  // must go through the shared client like every other AI route.
  it('fetchLayover ("Make the most of it") sends the token + locale, undefined when anonymous', async () => {
    const { default: i18n } = await import('../i18n')
    await i18n.changeLanguage('de')
    const mod = await import('./api')
    const post = vi.spyOn(mod.default, 'post').mockResolvedValue({ data: { feasible_to_exit: true } })
    const body = { city: 'Seoul', airport: 'ICN', duration_hours: 6, nationality: 'American', interests: ['food'] }
    const out = await mod.fetchLayover(body, 'tok-123')
    expect(out).toEqual({ feasible_to_exit: true })
    expect(post.mock.calls[0][0]).toBe('/layover')
    expect(post.mock.calls[0][1]).toEqual({ ...body, locale: 'de' })
    expect(post.mock.calls[0][2]).toEqual(authArg)
    await mod.fetchLayover(body)
    expect(post.mock.calls[1][2]).toBeUndefined()
  })
})

describe('workerError', () => {
  afterEach(() => { vi.resetModules() })

  it('translates the code, else uses the message, and reports session_revoked with the stream token', async () => {
    const { workerError } = await import('./api')
    const { onSessionRevoked } = await import('./sessionRevoked')
    const seen = []
    const off = onSessionRevoked((tok) => seen.push(tok))
    const { default: i18n } = await import('../i18n')
    expect(workerError({ message: 'x', code: 'email_unverified', status: 403 }, 't1').message)
      .toBe(i18n.t('errors:email_unverified'))
    expect(workerError({ message: 'Too many requests — wait 5 s', code: null, status: 429 }, 't1').message)
      .toBe('Too many requests — wait 5 s')
    expect(seen).toEqual([])
    workerError({ message: 'Signed out', code: 'session_revoked', status: 401 }, 't1')
    expect(seen).toEqual(['t1'])
    off()
  })
})
