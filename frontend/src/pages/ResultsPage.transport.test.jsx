// @vitest-environment jsdom
// Transport section renders only behind the multimodal flag AND when the
// backend streamed a transport section (additive — absent by default).
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

let emit = {}

vi.mock('../components/TripMap', () => ({ default: () => null }))
vi.mock('../utils/analytics', () => ({ track: vi.fn() }))
vi.mock('../context/AuthContext', async (orig) => {
  const auth = () => ({ user: { id: 1, username: 'u' }, token: 'tok', logout: () => {} })
  return { ...(await orig()), useAuth: auth, useOptionalAuth: auth }
})
vi.mock('../services/api', async (orig) => ({
  ...(await orig()),
  streamSearch: (sd, onResult, onDone) => { emit = { onResult, onDone }; return () => {} },
  getSerpapiConfigured: () => Promise.resolve(false),
  saveRecentSearch: () => Promise.resolve(),
}))
const cfg = vi.hoisted(() => ({ value: { features: { multimodal_transport: 1 } } }))
vi.mock('../hooks/useClientConfig', async (orig) => ({
  ...(await orig()),
  useClientConfig: () => ({ config: cfg.value, loaded: true }),
}))

import ResultsPage from './ResultsPage'
import { SearchDataProvider, useSearchData } from '../context/SearchDataContext'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const SD = { destination: 'Paris', origin: 'London', departure_date: '2027-04-01', return_date: '2027-04-05', interests: [], transport_modes: ['flight', 'train'] }
const TRANSPORT = {
  modes: ['train'],
  legs: [{ from: 'London', to: 'Paris', access_points: {}, options: [{ mode: 'train', summary: 'Eurostar', duration: '2h 20m', transfers: 0, price: { amount: 120, currency: 'USD', per: 'person', basis: 'estimate' }, source: 'estimate' }] }],
  notes: '',
}

function Starter() {
  const { setPendingSearchData } = useSearchData()
  useEffect(() => { setPendingSearchData(SD) }, [])
  return null
}
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)) })

let container, root
beforeEach(() => {
  cfg.value = { features: { multimodal_transport: 1 } }
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => [] })))
  window.scrollTo = vi.fn()
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.unstubAllGlobals()
})

async function renderWith() {
  act(() => root.render(<MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>))
  await wait(120)
  act(() => { emit.onResult('flights', { results: [] }, 'ai'); emit.onResult('transport', TRANSPORT, 'ai'); emit.onDone() })
  await wait(0)
  await act(async () => { container.querySelector('[data-tid="workspace.tab.discover"]')?.click() })
  await wait(0)
}

describe('Transport section in results', () => {
  it('renders when the flag is on and a transport section arrived', async () => {
    await renderWith()
    // The card mounts next to flights (body content is covered by the unit test;
    // sections start collapsed, so we assert the card, then expand and check).
    const card = container.querySelector('#section-transport')
    expect(card).toBeTruthy()
    await act(async () => { card.querySelector('button')?.click() })
    expect(container.textContent).toContain('Eurostar')
  })

  it('is absent when the flag is off', async () => {
    cfg.value = { features: {} }
    await renderWith()
    expect(container.querySelector('#section-transport')).toBeNull()
  })

  it('ground-only: hides the (empty) flights card but keeps the full progress count', async () => {
    SD.transport_modes = ['train']
    try {
      act(() => root.render(<MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>))
      await wait(120)
      // Older-SPA compatibility: the backend still streams an (empty) flights
      // section for a ground-only search, so the count is unchanged — but the
      // new SPA hides the empty flights card in favour of transport.
      act(() => { emit.onResult('flights', { results: [] }, 'ai'); emit.onResult('transport', TRANSPORT, 'ai') })
      await wait(0)
      // Flights still counts in the denominator (19, not 18).
      expect(container.textContent).toContain('/19')
      // The empty flights card is not rendered for a ground-only trip.
      expect(container.querySelector('#section-flights')).toBeNull()
      // Transport card is present in its place.
      expect(container.querySelector('#section-transport')).toBeTruthy()
    } finally {
      SD.transport_modes = ['flight', 'train']
    }
  })
})
