// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

const journeyState = { enabled: false, tripsApi: true }
const putSnapshot = vi.fn()
const recheckStressTest = vi.fn()
let emit = {}

vi.mock('../components/TripMap', () => ({ default: () => null }))
vi.mock('../utils/analytics', () => ({ track: vi.fn() }))
vi.mock('../hooks/useJourney', () => ({ useJourney: () => journeyState }))
vi.mock('../services/tripsApi', () => ({ putSnapshot: (...a) => putSnapshot(...a) }))
vi.mock('../context/AuthContext', async (orig) => {
  const auth = () => ({ user: { id: 1, username: 'u' }, token: 'tok', logout: () => {} })
  return { ...(await orig()), useAuth: auth, useOptionalAuth: auth }
})
vi.mock('../services/api', async (orig) => ({
  ...(await orig()),
  streamSearch: (sd, onResult, onDone) => { emit = { onResult, onDone }; return () => {} },
  recheckStressTest: (...a) => recheckStressTest(...a),
  getSerpapiConfigured: () => Promise.resolve(false),
  saveRecentSearch: () => Promise.resolve(),
}))

import ResultsPage, { MyPlanDrawer } from './ResultsPage'
import { SearchDataProvider, useSearchData } from '../context/SearchDataContext'
import { removeSlot, itineraryFingerprint } from '../utils/itineraryLayout'
import { snapshotFromResults } from '../utils/tripSnapshot'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const SEL = {
  flight: null, flights: [], hotel: null, activities: [{ name: 'Tower' }], places_to_see: [], walking_tours: [], sim: null,
  tips: [], getting_around: [], events: [], itinerary_slots: [], itinerary_notes: {}, itinerary_edits: {}, itinerary_layout: null,
}
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)) })

let container, root
beforeEach(() => {
  journeyState.enabled = false
  putSnapshot.mockReset().mockResolvedValue(undefined)
  recheckStressTest.mockReset().mockResolvedValue({ overall: 'green', findings: [] })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.unstubAllGlobals()
})

function mockFetch(postId = 77) {
  const fetchMock = vi.fn(async (url, opts) => {
    if (opts?.method === 'POST' || opts?.method === 'PUT') return { ok: true, json: async () => ({ id: postId }) }
    return { ok: true, json: async () => [] }
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const drawer = (props = {}) => (
  <MemoryRouter>
    <MyPlanDrawer isOpen onClose={() => {}} selections={SEL} planName="Trip" onPlanNameChange={() => {}}
      onRemoveSelection={() => {}} onViewPlan={() => {}} token="tok" searchData={{ destination: 'Lisbon' }} screenSearchData={{ destination: 'Lisbon' }}
      results={{ visa: { visa_type: 'e-visa', verification: { level: 'verified' } }, forex: { error: 'x' } }}
      loadedPlanId={null} onLoadPlan={() => {}} onClearLoadedPlan={() => {}} onClearSelections={() => {}} {...props} />
  </MemoryRouter>
)
const saveBtn = () => container.querySelector('[data-tid="drawer.save"]')

describe('MyPlanDrawer trip saving', () => {
  it('saves a snapshot with the new id after a save', async () => {
    mockFetch(77)
    act(() => root.render(drawer()))
    await flush()
    expect(saveBtn()).not.toBeNull()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(putSnapshot).toHaveBeenCalledTimes(1)
    const [token, id, snap] = putSnapshot.mock.calls[0]
    expect([token, id]).toEqual(['tok', 77])
    expect(snap.visa).toEqual({ visa_type: 'e-visa' })
    expect(snap).toEqual({ visa: { visa_type: 'e-visa' } })
    expect('forex' in snap).toBe(false)
  })

  it('skips the snapshot call when every section is empty', async () => {
    mockFetch()
    act(() => root.render(drawer({ results: { forex: { error: 'x' } } })))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(putSnapshot).not.toHaveBeenCalled()
  })

  it('does not snapshot on update when the on-screen search is another trip', async () => {
    mockFetch()
    act(() => root.render(drawer({ loadedPlanId: 5, screenSearchData: { destination: 'Porto' } })))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(putSnapshot).not.toHaveBeenCalled()
  })

  it('uses loadedPlanId on update', async () => {
    mockFetch()
    act(() => root.render(drawer({ loadedPlanId: 5, screenSearchData: { destination: 'Lisbon' } })))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(putSnapshot.mock.calls[0][1]).toBe(5)
  })

  it('shows no error when the snapshot call is rejected', async () => {
    mockFetch()
    putSnapshot.mockRejectedValue(new Error('404'))
    act(() => root.render(drawer()))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(container.textContent).toContain('Plan saved!')
    expect(container.textContent).not.toContain('Save failed')
  })

  it('shows "Open trip" only with the journey on', async () => {
    mockFetch(77)
    act(() => root.render(drawer()))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    expect(container.querySelector('[data-tid="drawer.open-trip"]')).toBeNull()
    act(() => root.unmount()); root = createRoot(container)
    journeyState.enabled = true
    act(() => root.render(drawer()))
    await flush()
    await act(async () => { saveBtn().click() })
    await flush()
    const link = container.querySelector('[data-tid="drawer.open-trip"]')
    expect(link.getAttribute('href')).toBe('/trips/77')
    expect(link.textContent).toBe('Open trip')
  })

  it('has the teal header, no slate-500', async () => {
    mockFetch()
    act(() => root.render(drawer()))
    await flush()
    expect(container.innerHTML).not.toContain('slate-500')
    expect(container.innerHTML).toContain('from-teal-700 to-teal-800')
  })
})

describe('ResultsPage with a pending plan', () => {
  const ITIN = { days: [{ day_number: 1, slots: [{ time_of_day: 'morning', activity: 'Tower' }, { time_of_day: 'afternoon', activity: 'Lunch' }] }] }
  const SD = { destination: 'Lisbon', departure_date: '2027-04-01', return_date: '2027-04-08', origin: 'NYC', interests: [] }
  const layout = { ...removeSlot(ITIN, null, '1-afternoon'), fingerprint: itineraryFingerprint(ITIN) }
  const PLAN = { id: 9, name: 'Saved', search_data: SD, selections: { ...SEL, itinerary_layout: layout } }

  function Starter() {
    const { setPendingSearchData, setPendingPlan } = useSearchData()
    useEffect(() => { setPendingPlan(PLAN); setPendingSearchData(SD) }, [])
    return null
  }

  it('loads the plan once the search starts, then clears it; re-check carries plan_id', async () => {
    mockFetch()
    act(() => root.render(
      <MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>,
    ))
    await act(async () => { await new Promise((r) => setTimeout(r, 120)) })
    act(() => { emit.onResult('itinerary', ITIN); emit.onResult('stress_test', { overall: 'amber', findings: [] }); emit.onDone() })
    await flush()
    expect(container.textContent).toContain('Editing saved')
    // Workspace is the only view now: the re-check lives in the Itinerary Studio
    // tab, inside the Trip Optimize section, which (like every section) starts collapsed.
    await act(async () => { container.querySelector('[data-tid="workspace.tab.itinerary"]').click() })
    await act(async () => { container.querySelector('#section-stress_test [data-tid="results.section.toggle"]').click() })
    const btn = [...container.querySelectorAll('button')].find((b) => /Re-check my edited plan/.test(b.textContent))
    expect(btn).toBeTruthy()
    await act(async () => { btn.click() })
    expect(recheckStressTest).toHaveBeenCalledTimes(1)
    expect(recheckStressTest.mock.calls[0][0].plan_id).toBe(9)
  })

  it('shows only the workspace view — no badge strip, no cards/timeline toggle, accordions start closed', async () => {
    mockFetch()
    act(() => root.render(
      <MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>,
    ))
    await act(async () => { await new Promise((r) => setTimeout(r, 120)) })
    act(() => { emit.onResult('itinerary', ITIN); emit.onResult('stress_test', { overall: 'green', findings: [] }); emit.onDone() })
    await flush()
    // The 3-tab workspace is the only view: Discover / Itinerary Studio / Logistics & Wallet (no Deals & Budget).
    expect(container.querySelector('[data-tid="workspace.tabs"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="workspace.tab.discover"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="workspace.tab.itinerary"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="workspace.tab.wallet"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="workspace.tab.deals"]')).toBeNull()
    // The per-section badge strip is gone.
    expect(container.querySelector('[data-tid^="results.badge."]')).toBeNull()
    // The Cards/Timeline toggle is gone.
    expect(container.querySelector('[data-tid="page.view-cards"]')).toBeNull()
    expect(container.querySelector('[data-tid="page.view-timeline"]')).toBeNull()
    // Every section accordion starts collapsed.
    await act(async () => { container.querySelector('[data-tid="workspace.tab.itinerary"]').click() })
    // The trip carbon footprint (formerly on Deals & Budget) now closes the Itinerary Studio tab.
    expect(container.querySelector('#section-carbon')).not.toBeNull()
    const toggles = [...container.querySelectorAll('[data-tid="results.section.toggle"]')]
    expect(toggles.length).toBeGreaterThan(0)
    expect(toggles.every((b) => b.getAttribute('aria-expanded') === 'false')).toBe(true)
    await act(async () => { toggles[0].click() })
    expect(toggles[0].getAttribute('aria-expanded')).toBe('true')
    // The carbon extra is now a collapsible card too, closed by default; its body
    // mounts only once expanded (matching the agent section accordions).
    const carbonToggle = container.querySelector('[data-tid="results.carbon.toggle"]')
    expect(carbonToggle).not.toBeNull()
    expect(carbonToggle.getAttribute('aria-expanded')).toBe('false')
    expect(container.querySelector('#section-body-carbon')).toBeNull()
    await act(async () => { carbonToggle.click() })
    expect(carbonToggle.getAttribute('aria-expanded')).toBe('true')
    expect(container.querySelector('#section-body-carbon')).not.toBeNull()
    // The full day-by-day itinerary card after Trip Optimize is gone (studio timeline only).
    expect(container.querySelector('#section-itinerary')).toBeNull()
    // The "Book this trip" booking-links section is gone from the itinerary.
    expect(container.querySelector('[data-tid="booking.links"]')).toBeNull()
  })
})

describe('snapshot shape', () => {
  it('is the five keys', () => {
    expect(Object.keys(snapshotFromResults({})).sort()).toEqual(['emergency_card', 'forex', 'packing_list', 'visa', 'weather'])
  })
})

// Incremental Itinerary Studio (Item C): the Best Value, Budget Planner, trip
// Carbon and Trip Optimization cards are no longer hidden until the whole
// stream finishes — each is on screen and fills in as results arrive, like the
// Logistics & Wallet sections.
describe('Itinerary Studio streams incrementally (no onDone yet)', () => {
  const FLIGHT = { airline: 'TestAir', flight_number: 'TA1', price_usd: 500, source: 'live', outbound: { airline: 'TestAir', flight_number: 'TA1', stops: 0, duration_minutes: 600 }, return: { stops: 0, duration_minutes: 600 } }
  const HOTEL = { name: 'Hotel A', star_rating: 3, price_per_night_usd: 100, review_score: 8 }
  const ACT = { name: 'Tower', price_usd: 10, similarity_score: 0.4, city: 'Lisbon' }
  const ITIN = { days: [{ day_number: 1, slots: [{ time_of_day: 'morning', activity: 'Tower' }] }] }
  const SD = { destination: 'Lisbon', departure_date: '2027-04-01', return_date: '2027-04-08', origin: 'NYC', interests: [], budget_usd: 5000, num_travelers: 2, adults: 2, children: 0, seniors: 0, infants: 0 }

  function Starter() {
    const { setPendingSearchData } = useSearchData()
    useEffect(() => { setPendingSearchData(SD) }, [])
    return null
  }
  const startStreaming = async () => {
    act(() => root.render(
      <MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>,
    ))
    await act(async () => { await new Promise((r) => setTimeout(r, 120)) })
    act(() => {
      emit.onResult('flights', { results: [FLIGHT] })
      emit.onResult('hotels', { results: [HOTEL] })
      emit.onResult('activities', { results: [ACT] })
      emit.onResult('itinerary', ITIN)
    })
    await flush()
    await act(async () => { container.querySelector('[data-tid="workspace.tab.itinerary"]').click() })
  }

  it('shows the Best Value, Budget, Carbon and Trip Optimization cards before the stream finishes', async () => {
    mockFetch()
    await startStreaming()
    // Studio extra cards are on screen (headers persistent, closed by default).
    expect(container.querySelector('#section-best_value')).not.toBeNull()
    expect(container.querySelector('[data-tid="results.best_value.toggle"]')).not.toBeNull()
    expect(container.querySelector('#section-budget_planner')).not.toBeNull()
    expect(container.querySelector('[data-tid="results.budget_planner.toggle"]')).not.toBeNull()
    expect(container.querySelector('#section-carbon')).not.toBeNull()
    expect(container.querySelector('[data-tid="results.carbon.toggle"]')).not.toBeNull()
    // Trip Optimization placeholder is present even though stress_test has not
    // arrived and the stream is not done.
    const stress = container.querySelector('#section-stress_test')
    expect(stress).not.toBeNull()
    const toggle = stress.querySelector('[data-tid="results.section.toggle"]')
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    // The bodies mount only when expanded (closed by default).
    expect(container.querySelector('#section-body-carbon')).toBeNull()
  })

  it('renders a live stress_test_partial preview, then the final audit replaces it', async () => {
    mockFetch()
    await startStreaming()
    act(() => {
      emit.onResult('agent_status', { agent: 'stress_test', phase: 'checking', round: 1, max_rounds: 2 })
      emit.onResult('stress_test_partial', { overall: 'amber', score: 70, summary: 'Preliminary review in progress', findings: [], mitigated: [], iterations: 1 })
    })
    await flush()
    // Expand the Trip Optimization card and see the preview snapshot.
    await act(async () => { container.querySelector('#section-stress_test [data-tid="results.section.toggle"]').click() })
    expect(container.querySelector('[data-tid="optimization.progress"]')).not.toBeNull()
    expect(container.textContent).toContain('Preliminary review in progress')
    // The final audit lands and replaces the preview.
    act(() => { emit.onResult('stress_test', { overall: 'green', score: 95, summary: 'Final audit complete', findings: [], mitigated: [], iterations: 2, resolved: true }) })
    await flush()
    expect(container.textContent).toContain('Final audit complete')
    expect(container.textContent).not.toContain('Preliminary review in progress')
  })
})
