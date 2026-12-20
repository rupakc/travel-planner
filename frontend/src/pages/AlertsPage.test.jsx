// @vitest-environment jsdom
// Re-enabled Alerts hub: config feature-detection (the new `config.alerts`
// discovery block with a fallback to the legacy feature flags), all four watch
// kinds listed, and the live-prices-off state (read still works, create gated).
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

const auth = { token: 'tok', user: { username: 'u', email: null }, preferences: {} }
vi.mock('../context/AuthContext', () => ({ useAuth: () => auth, useOptionalAuth: () => auth }))
vi.mock('../context/AlertsContext', () => ({
  useAlerts: () => ({
    caps: { serpapi: true, fareWatch: true, email: true },
    watchesChanged: vi.fn(), refresh: vi.fn(), markSeen: vi.fn(), watchVersion: 0,
  }),
}))
vi.mock('../context/SearchDataContext', () => ({ useSearchData: () => ({ setPendingSearchData: vi.fn() }) }))
vi.mock('../utils/analytics', () => ({ track: vi.fn() }))

// Keep the v2 header / card extras out of the way: their presence is a proxy
// for "v2 is on", and their internals (savings, deal-hunter, stories) have
// their own suites.
vi.mock('../components/alerts2/AlertsV2Header', () => ({ default: () => <div data-testid="v2-header" /> }))
vi.mock('../components/alerts2/WatchCardExtras', () => ({ default: () => <div data-testid="v2-extras" /> }))

const FARE = {
  id: 7, status: 'active', origin_label: 'Berlin', destination_label: 'Lisbon', departure_date: '2099-12-01',
  return_date: '2099-12-08', num_travelers: 1, baseline_price: 500, last_price: 454, lowest_price: 454,
  check_count: 2, alert_mode: 'any_drop', target_price: null, flexible_days: 0, email_enabled: false,
  history: [{ price: 500 }, { price: 454 }],
}
const HOTEL = {
  id: 11, kind: 'hotel', status: 'active', title: 'Hotel Aurora', subtitle: 'Lisbon',
  currency: 'USD', baseline_price: 820, last_price: 790, lowest_price: 790, alert_mode: 'any_drop',
  history: [{ price: 820 }, { price: 790 }], subject: { city: 'Lisbon', check_in: '2099-12-01', check_out: '2099-12-05' },
}
const ACTIVITY = {
  id: 12, kind: 'activity', status: 'active', title: 'Tram 28 tour', subtitle: 'Lisbon',
  currency: 'USD', baseline_price: 40, last_price: 36, lowest_price: 36, alert_mode: 'any_drop',
  history: [{ price: 40 }, { price: 36 }], subject: { name: 'Tram 28 tour', travellers: 2 },
}
// A pending, not-yet-checked trip watch: no price yet.
const TRIP = {
  id: 13, kind: 'trip', status: 'active', title: 'Lisbon getaway', currency: 'USD',
  alert_mode: 'any_drop', pending_first_check: true, last_price: null, baseline_price: null, history: [],
}

const api = vi.hoisted(() => ({
  listFareWatches: vi.fn(), listPriceWatches: vi.fn(),
  checkFareWatchNow: vi.fn(), checkPriceWatchNow: vi.fn(), updateFareWatch: vi.fn(), updatePriceWatch: vi.fn(),
  deleteFareWatch: vi.fn(), deletePriceWatch: vi.fn(), liveCheckWatch: vi.fn(),
}))
vi.mock('../services/api', () => api)

let config = {}
vi.mock('../hooks/useClientConfig', () => ({
  useClientConfig: () => ({ config, loaded: true }),
}))

import AlertsPage from './AlertsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root

async function show() {
  await act(async () => root.render(<MemoryRouter initialEntries={['/alerts']}><AlertsPage /></MemoryRouter>))
  await act(async () => { await new Promise((r) => setTimeout(r, 0)) })
}
const has = (sel) => container.querySelector(sel) != null

beforeEach(() => {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  localStorage.clear()
  config = {}
  vi.clearAllMocks()
  api.listFareWatches.mockImplementation(async () => [FARE])
  api.listPriceWatches.mockImplementation(async () => [HOTEL, ACTIVITY, TRIP])
})
afterEach(() => { act(() => root.unmount()); container.remove() })

describe('AlertsPage — config discovery', () => {
  it('the new config.alerts block turns v2 on', async () => {
    config = { alerts: { api: 2, price_alerts_v2: true, live_prices: true }, features: {} }
    await show()
    expect(has('[data-testid="v2-header"]')).toBe(true)
  })

  it('falls back to the legacy feature flags when there is no alerts block', async () => {
    config = { features: { alerts_api: 2, price_alerts_v2: true, live_prices: true } }
    await show()
    expect(has('[data-testid="v2-header"]')).toBe(true)
  })

  it('an old backend (no alerts block, no alerts_api) stays on the classic page', async () => {
    config = { features: { price_alerts_v2: true } }
    localStorage.setItem('tp_alerts2', '1')
    await show()
    expect(has('[data-testid="v2-header"]')).toBe(false)
    // but the watches still list
    expect(container.textContent).toContain('Lisbon')
  })
})

describe('AlertsPage — all four kinds', () => {
  beforeEach(() => { config = { alerts: { api: 2, price_alerts_v2: true, live_prices: true }, features: {} } })

  it('lists a flight, hotel, activity and trip watch together', async () => {
    await show()
    expect(has('#watch-7')).toBe(true)          // fare watch
    expect(has('#price-watch-11')).toBe(true)   // hotel
    expect(has('#price-watch-12')).toBe(true)   // activity
    expect(has('#price-watch-13')).toBe(true)   // trip
    // filter chips carry a count per kind
    expect(container.querySelector('[data-tid="alerts.filter-hotel"]').textContent).toContain('1')
    expect(container.querySelector('[data-tid="alerts.filter-trip"]').textContent).toContain('1')
  })

  it('shows a pending watch honestly ("No price yet")', async () => {
    await show()
    const trip = container.querySelector('#price-watch-13')
    expect(trip.textContent).toContain('No price yet')
  })
})

describe('AlertsPage — live prices off', () => {
  beforeEach(() => { config = { alerts: { api: 2, price_alerts_v2: true, live_prices: false }, features: {} } })

  it('still lists watches (read/manage work without a key) and mounts the header', async () => {
    await show()
    expect(has('[data-testid="v2-header"]')).toBe(true)   // header hosts the "live paused" state
    expect(has('#watch-7')).toBe(true)
    expect(has('#price-watch-11')).toBe(true)
    expect(has('#price-watch-13')).toBe(true)
  })

  it('the empty state explains live prices are off (create disabled) rather than hiding the feature', async () => {
    api.listFareWatches.mockImplementation(async () => [])
    api.listPriceWatches.mockImplementation(async () => [])
    await show()
    // v2 + canCreate=false => the "needs live prices" copy, not the how-to-watch copy
    expect(container.textContent).toContain('needs live prices')
  })
})
