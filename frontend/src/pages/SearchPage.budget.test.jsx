// @vitest-environment jsdom
// Search form budget: it is for the whole trip and everyone travelling, it is
// never pre-filled from the saved spending style (Preferences budget_category:
// a hint, never an amount), and a search never rewrites that style.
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
let clientConfig = { features: { trip_type: true, carbon_appetite: true, spending_style: true } }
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
  clientConfig = { features: { trip_type: true, carbon_appetite: true, spending_style: true } }
  api.getRecentSearches.mockImplementation(() => Promise.resolve([]))
})
afterEach(async () => {
  act(() => root.unmount()); container.remove()
  await act(async () => { await i18n.changeLanguage('en') })
})

const prefs = (over = {}) => ({
  budget_category: 'medium', nationality: 'Indian', current_residence: 'Pune', residence_permits: [], existing_visas: [],
  interests: ['food'], num_travelers: 4, adults: 2, children: 2, seniors: 0, infants: 0, accessibility_needs: [], ...over,
})
const help = () => q('search.budget-help').textContent
const syncedPrefs = () => auth.updatePreferences.mock.calls.at(-1)[0]

describe('Search form — budget and the saved spending style', () => {
  it('says what the budget covers, and the field points at that sentence', async () => {
    await mount()
    expect(help()).toBe('For the whole trip and everyone travelling.')
    expect(q('search.budget').getAttribute('aria-describedby')).toBe(q('search.budget-help').id)
  })

  it.each(['low', 'medium', 'high'])('never types an amount for the saved style "%s"', async (style) => {
    auth.preferences = prefs({ budget_category: style })
    await mount()
    expect(q('search.budget').value).toBe('')
    await submit()
    expect(lastSearch().budget_usd).toBeNull()
    // the party from Preferences is still pre-filled
    expect(lastSearch().num_travelers).toBe(4)
  })

  it('names a chosen style as a hint only while the budget is empty', async () => {
    auth.preferences = prefs({ budget_category: 'high' })
    await mount()
    expect(help()).toBe('For the whole trip and everyone travelling. No budget set. Your saved spending style (Luxury) is used as a hint, not as a limit.')
    expect(help()).not.toMatch(/[$0-9]/)
    setRange(q('search.budget'), 2500)
    expect(help()).toBe('For the whole trip and everyone travelling.')
  })

  it('shows no hint for the default style, or against a backend that does not pass it on', async () => {
    auth.preferences = prefs({ budget_category: 'medium' })
    await mount()
    expect(help()).toBe('For the whole trip and everyone travelling.')
    act(() => root.unmount()); container.remove()
    clientConfig = { features: { trip_type: true, carbon_appetite: true } }
    auth.preferences = prefs({ budget_category: 'low' })
    await mount()
    expect(help()).toBe('For the whole trip and everyone travelling.')
  })

  it('a search keeps the saved style, whatever budget was typed', async () => {
    auth.preferences = prefs({ budget_category: 'high' })
    await mount()
    setRange(q('search.budget'), 900) // used to rewrite the style to "low"
    await submit()
    expect(lastSearch().budget_usd).toBe(900)
    // the backend keeps the stored style, so this tab's (maybe older) copy is not sent
    expect(syncedPrefs()).not.toHaveProperty('budget_category')
    expect(syncedPrefs()).toMatchObject({ nationality: 'Indian', current_residence: 'Pune', num_travelers: 4 })
  })

  it('an older backend is sent the stored style back, so its default cannot reset it', async () => {
    clientConfig = { features: { trip_type: true, carbon_appetite: true } }
    auth.preferences = prefs({ budget_category: 'high' })
    await mount()
    setRange(q('search.budget'), 900)
    await submit()
    expect(syncedPrefs().budget_category).toBe('high')
  })

  it('sends no style when the saved one is unknown (the backend keeps its own)', async () => {
    await mount()
    await submit()
    expect(syncedPrefs()).not.toHaveProperty('budget_category')
  })

  it('accepts any integer, not only multiples of 100, and submits it as budget_usd', async () => {
    await mount()
    const budget = q('search.budget')
    expect(budget.getAttribute('step')).toBe('1')
    setRange(budget, 1234)
    await submit()
    expect(lastSearch().budget_usd).toBe(1234)
  })

  it('the hint is translated', async () => {
    auth.preferences = prefs({ budget_category: 'low' })
    await act(async () => { await i18n.changeLanguage('es') })
    await mount()
    expect(help()).toBe('Para todo el viaje y todas las personas que viajan. Sin presupuesto. Tu estilo de gasto guardado (Económico) se usa como pista, no como límite.')
  })
})
