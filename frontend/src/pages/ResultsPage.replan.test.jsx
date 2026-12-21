// @vitest-environment jsdom
// handleReplanWith (CONTRACTS C1/C7): the generic re-plan used by the Carbon
// planner and Trip Optimization merges a C1 patch into the search and re-runs it.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

const searches = []
let emit = {}
const track = vi.fn()

vi.mock('../components/TripMap', () => ({ default: () => null }))
vi.mock('../utils/analytics', () => ({ track: (...a) => track(...a) }))
// Stand-in for the footprint card: one button per patch, calling onReplan
vi.mock('../components/CarbonFootprint', () => ({
  default: ({ mode, onReplan }) => (mode === 'results' ? (
    <div data-testid="carbon-stub">
      <button type="button" data-testid="replan-carbon"
        onClick={() => onReplan({ carbon_target_kg: 580, carbon_targets: { flights: 180, transport: 50 }, carbon_appetite: 0.16, origin: 'HACK' })} />
      <button type="button" data-testid="replan-empty" onClick={() => onReplan({ nonsense: 1 })} />
    </div>
  ) : null),
}))
vi.mock('../context/AuthContext', async (orig) => {
  const auth = () => ({ user: { id: 1, username: 'u' }, token: 'tok', logout: () => {} })
  return { ...(await orig()), useAuth: auth, useOptionalAuth: auth }
})
vi.mock('../services/api', async (orig) => ({
  ...(await orig()),
  streamSearch: (sd, onResult, onDone) => { searches.push(sd); emit = { onResult, onDone }; return () => {} },
  getSerpapiConfigured: () => Promise.resolve(false),
  saveRecentSearch: () => Promise.resolve(),
}))

import ResultsPage from './ResultsPage'
import { SearchDataProvider, useSearchData } from '../context/SearchDataContext'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const SD = {
  destination: 'Paris', origin: 'London', departure_date: '2027-04-01', return_date: '2027-04-05', interests: [],
  carbon_appetite: 0.5, optimizations: [{ id: 'f1', title: 'Slow down day 2', detail: null, category: 'pacing' }],
}
const ITIN = { days: [{ day_number: 1, slots: [{ time_of_day: 'morning', activity: 'Louvre' }] }] }

function Starter() {
  const { setPendingSearchData } = useSearchData()
  useEffect(() => { setPendingSearchData(SD) }, [])
  return null
}
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)) })

let container, root
beforeEach(() => {
  searches.length = 0
  track.mockReset()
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

async function renderDone() {
  act(() => root.render(<MemoryRouter><SearchDataProvider><Starter /><ResultsPage /></SearchDataProvider></MemoryRouter>))
  await wait(120)
  act(() => { emit.onResult('itinerary', ITIN); emit.onResult('stress_test', { overall: 'green', findings: [] }); emit.onDone() })
  await wait(0)
  await act(async () => { container.querySelector('[data-tid="workspace.tab.itinerary"]').click() })
  await act(async () => { container.querySelector('[data-tid="results.carbon.toggle"]').click() })
}

describe('ResultsPage handleReplanWith', () => {
  it('merges the C1 patch into the search and re-runs it', async () => {
    await renderDone()
    expect(searches).toHaveLength(1)
    await act(async () => { container.querySelector('[data-testid="replan-carbon"]').click() })
    await wait(120)
    expect(searches).toHaveLength(2)
    expect(searches[1]).toEqual({
      ...SD,
      carbon_target_kg: 580,
      carbon_targets: { flights: 180, transport: 50 },
      carbon_appetite: 0.16,
    })
    expect(searches[1].origin).toBe('London') // non-C1 keys never leak in
    expect(track).toHaveBeenCalledWith('replan_with', 'results', { keys: 'carbon_target_kg,carbon_targets,carbon_appetite', optimizations: 0 })
    expect(window.scrollTo).toHaveBeenCalled()
  })

  it('does nothing for a patch with no C1 field', async () => {
    await renderDone()
    await act(async () => { container.querySelector('[data-testid="replan-empty"]').click() })
    await wait(120)
    expect(searches).toHaveLength(1)
  })
})
