// @vitest-environment jsdom
// Search form trip options: Round trip / One way radio group and the
// Carbon footprint dial (TravelSearchRequest trip_type / carbon_appetite).
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

const setPendingSearchData = vi.fn()
const auth = { token: 't', user: { username: 'jane' }, preferences: null, updatePreferences: vi.fn() }
vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }))
vi.mock('../context/SearchDataContext', () => ({
  useSearchData: () => ({ setPendingSearchData, hasSearchResults: false, clearSearchResults: vi.fn() }),
}))
vi.mock('../hooks/useJourney', () => ({ useJourney: () => ({ enabled: false }) }))
// The trip-type picker and carbon dial are feature-gated; the current backend sends both flags.
let clientConfig = { features: { trip_type: true, carbon_appetite: true } }
vi.mock('../hooks/useClientConfig', async (importOriginal) => ({
  ...(await importOriginal()),
  useClientConfig: () => ({ config: clientConfig, loaded: true }),
}))
vi.mock('../hooks/useFirstRunTour', () => ({
  default: () => ({ open: false, start: vi.fn(), close: vi.fn() }),
}))
const api = vi.hoisted(() => ({
  discoverDestinations: vi.fn(), compareDestination: vi.fn(),
  getRecentSearches: vi.fn(() => Promise.resolve([])), saveRecentSearch: vi.fn(() => Promise.resolve()), deleteRecentSearch: vi.fn(),
}))
vi.mock('../services/api', () => api)
vi.mock('../components/ui/AirportSearch', () => ({
  default: ({ value }) => <input data-dest readOnly value={value || ''} />,
}))

import i18n from '../i18n'
import SearchPage from './SearchPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root
const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)

async function mount() {
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
  await act(async () => root.render(<MemoryRouter initialEntries={['/']}><SearchPage /></MemoryRouter>))
}
const returnLabel = () => container.querySelector('label[for="search-return-date"]').textContent.trim()
const setRange = (el, value) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(value))
  el.dispatchEvent(new Event('input', { bubbles: true }))
})
const submit = () => act(async () => {
  container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
})
const lastSearch = () => setPendingSearchData.mock.calls.at(-1)[0]

beforeEach(() => {
  setPendingSearchData.mockClear(); auth.updatePreferences.mockClear(); api.saveRecentSearch.mockClear()
  auth.preferences = null
  clientConfig = { features: { trip_type: true, carbon_appetite: true } }
  api.getRecentSearches.mockImplementation(() => Promise.resolve([]))
})
afterEach(async () => {
  act(() => root.unmount()); container.remove()
  await act(async () => { await i18n.changeLanguage('en') })
})

describe('Search form — trip type', () => {
  it('hides the trip-type picker and carbon dial against an older backend (no flags)', async () => {
    clientConfig = { features: {} }
    await mount()
    expect(q('search.trip-type')).toBeNull()
    expect(q('search.carbon-appetite')).toBeNull()
    // The legacy form keeps the optional "Return" field (blank = one way)
    expect(returnLabel()).toBe('Return')
    expect(q('search.return-date').required).toBe(false)
  })

  it('is an accessible radio group that defaults to round trip', async () => {
    await mount()
    const group = q('search.trip-type')
    expect(group.getAttribute('role')).toBe('radiogroup')
    expect(group.getAttribute('aria-labelledby')).toBeTruthy()
    const radios = group.querySelectorAll('input[type="radio"]')
    expect(radios).toHaveLength(2)
    expect(new Set([...radios].map(r => r.name)).size).toBe(1) // one group: arrow keys move between them
    expect(q('search.trip-type-round-trip').checked).toBe(true)
    expect(q('search.trip-type-one-way').checked).toBe(false)
    expect(returnLabel()).toBe('Return')
    expect(q('search.return-date').required).toBe(true)
  })

  it('one way relabels the second date "Trip ends", makes it optional and explains it', async () => {
    await mount()
    await act(async () => q('search.trip-type-one-way').click())
    expect(q('search.trip-type-one-way').checked).toBe(true)
    expect(returnLabel()).toBe('Trip ends')
    const ret = q('search.return-date')
    expect(ret.required).toBe(false)
    const hint = document.getElementById(ret.getAttribute('aria-describedby'))
    expect(hint.textContent).toMatch(/No return flight/)
    // and back again
    await act(async () => q('search.trip-type-round-trip').click())
    expect(returnLabel()).toBe('Return')
    expect(q('search.return-date').required).toBe(true)
    expect(q('search.return-date').getAttribute('aria-describedby')).toBeNull()
  })

  it('sends trip_type in the search and keeps the trip end for one way', async () => {
    await mount()
    await submit()
    expect(lastSearch().trip_type).toBe('round_trip')
    await act(async () => q('search.trip-type-one-way').click())
    await submit()
    expect(lastSearch().trip_type).toBe('one_way')
    expect(lastSearch().return_date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })

  it('one way with no trip end sends return_date null', async () => {
    await mount()
    await act(async () => q('search.trip-type-one-way').click())
    const ret = q('search.return-date')
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(ret, '')
      ret.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await submit()
    expect(lastSearch()).toMatchObject({ trip_type: 'one_way', return_date: null })
  })

  it('relabels in German too', async () => {
    await act(async () => { await i18n.changeLanguage('de') })
    await mount()
    await act(async () => q('search.trip-type-one-way').click())
    expect(returnLabel()).toBe('Reiseende')
  })
})

describe('Search form — carbon footprint dial', () => {
  it('mirrors the discovery style dial and defaults to balanced', async () => {
    await mount()
    const dial = q('search.carbon-appetite')
    const serendipity = q('search.serendipity')
    for (const attr of ['type', 'min', 'max', 'step']) expect(dial.getAttribute(attr)).toBe(serendipity.getAttribute(attr))
    expect(dial.className).toBe(serendipity.className)
    expect(dial.value).toBe('0.5')
    expect(dial.getAttribute('aria-valuetext')).toMatch(/Balanced/)
    expect(container.textContent).toContain('Low-carbon')
    expect(container.textContent).toContain('Flexible')
  })

  it('moves through the bands and sends carbon_appetite', async () => {
    await mount()
    const dial = q('search.carbon-appetite')
    setRange(dial, 0.1)
    expect(dial.getAttribute('aria-valuetext')).toMatch(/Low-carbon/)
    expect(document.getElementById(dial.getAttribute('aria-describedby')).textContent).toMatch(/trains/)
    await submit()
    expect(lastSearch().carbon_appetite).toBe(0.1)
    setRange(dial, 0.9)
    expect(dial.getAttribute('aria-valuetext')).toMatch(/Flexible/)
    await submit()
    expect(lastSearch().carbon_appetite).toBe(0.9)
  })

  it('renders the Trip pace block below the carbon footprint dial', async () => {
    await mount()
    const carbon = q('search.carbon-appetite')
    const pace = document.getElementById('search-pace-label')
    expect(carbon).toBeTruthy()
    expect(pace).toBeTruthy()
    // Carbon dial comes before the Trip pace label in document order
    expect(carbon.compareDocumentPosition(pace) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })
})

describe('Search form — persistence', () => {
  it('two-way binds both options to preferences and recent searches', async () => {
    await mount()
    await act(async () => q('search.trip-type-one-way').click())
    setRange(q('search.carbon-appetite'), 0.2)
    await submit()
    expect(auth.updatePreferences).toHaveBeenCalledWith(expect.objectContaining({ trip_type: 'one_way', carbon_appetite: 0.2 }))
    expect(api.saveRecentSearch).toHaveBeenCalledWith('t', expect.objectContaining({ trip_type: 'one_way', carbon_appetite: 0.2 }))
  })

  it('pre-fills from saved preferences', async () => {
    auth.preferences = { trip_type: 'one_way', carbon_appetite: 0.85 }
    await mount()
    expect(q('search.trip-type-one-way').checked).toBe(true)
    expect(q('search.carbon-appetite').value).toBe('0.85')
  })

  it('preferences from an older server (no fields) keep the defaults', async () => {
    auth.preferences = { nationality: 'American' }
    await mount()
    expect(q('search.trip-type-round-trip').checked).toBe(true)
    expect(q('search.carbon-appetite').value).toBe('0.5')
  })

  it('re-running a recent search restores both options', async () => {
    const future = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10)
    api.getRecentSearches.mockImplementation(() => Promise.resolve([{
      id: 'r1', search: {
        origin: 'London', destination: 'Paris', departure_date: future, return_date: null, stops: [],
        nationality: 'British', interests: [], adults: 1, trip_type: 'one_way', carbon_appetite: 0.1,
      },
    }]))
    await mount()
    await act(async () => { await Promise.resolve() })
    if (!q('search.recent-load')) await act(async () => q('search.recent-toggle').click())
    await act(async () => q('search.recent-load').click())
    expect(q('search.trip-type-one-way').checked).toBe(true)
    expect(q('search.carbon-appetite').value).toBe('0.1')
    await act(async () => q('search.recent-rerun').click())
    expect(lastSearch()).toMatchObject({ trip_type: 'one_way', carbon_appetite: 0.1, return_date: null })
  })

  it('Compare carries both options and its own trip type toggle', async () => {
    await mount()
    await act(async () => q('search.trip-type-one-way').click())
    setRange(q('search.carbon-appetite'), 0.25)
    await act(async () => q('search.mode-compare').click())
    expect(q('search.compare.trip-type-one-way').checked).toBe(true)
    expect(container.querySelector('label[for="search-compare-return"]').textContent.trim()).toBe('Trip ends')
  })
})
