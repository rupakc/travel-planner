// @vitest-environment jsdom
// Search Criteria panel (ResultsPage SearchPanel): the Results-page re-run form
// must carry the SAME fields as the Search form — including the three that used
// to be missing: intermediate stops (multi-city), the serendipity / discovery
// dial and the trip pace — and submit them back correctly.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('../hooks/useClientConfig', async (importOriginal) => ({
  ...(await importOriginal()),
  useClientConfig: () => ({ config: { features: {} }, loaded: true }),
}))
// AirportSearch would otherwise run its own typeahead/network; a plain input is
// enough — the panel reads city values from searchData, not from typing here.
vi.mock('../components/ui/AirportSearch', () => ({
  default: ({ label, value }) => (
    <label>{label}<input data-airport readOnly value={value || ''} /></label>
  ),
}))
vi.mock('../services/api', async (importOriginal) => ({
  ...(await importOriginal()),
  resolveAirportCodes: vi.fn(() => Promise.resolve({})),
}))

import '../i18n'
import { SearchPanel } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let container, root
const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
const onUpdateSearch = vi.fn()

const SD = (over = {}) => ({
  origin: 'New York', destination: 'Tokyo',
  departure_date: '2027-04-01', return_date: '2027-04-08',
  nationality: 'American', residence_permits: [], existing_visas: [], interests: [],
  budget_usd: null, num_travelers: 2, adults: 2, seniors: 0, children: 0, infants: 0,
  accessibility_needs: [], serendipity: 0.35, pace: 'relaxed',
  destinations: ['Osaka', 'Tokyo'], destination_nights: [3, null],
  ...over,
})

const mount = async (searchData) => act(async () => {
  root.render(<SearchPanel searchData={searchData} isOpen onToggle={() => {}} onUpdateSearch={onUpdateSearch} />)
})
const setRange = (el, value) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(value))
  el.dispatchEvent(new Event('input', { bubbles: true }))
})
const submit = () => act(async () => {
  container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
})
const lastUpdate = () => onUpdateSearch.mock.calls.at(-1)[0]

beforeEach(() => {
  onUpdateSearch.mockClear()
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
})

describe('SearchPanel comprehensive fields', () => {
  it('renders the stops editor, serendipity dial and trip-pace radiogroup', async () => {
    await mount(SD())
    // Intermediate stops: a pre-existing stop row plus an "add a stop" affordance.
    expect(q('searchPanel.stop-nights')).not.toBeNull()
    expect(q('searchPanel.stop-remove')).not.toBeNull()
    expect(q('searchPanel.stop-add')).not.toBeNull()
    // Serendipity / discovery dial, restored from the search.
    const dial = q('searchPanel.serendipity')
    expect(dial).not.toBeNull()
    expect(dial.value).toBe('0.35')
    // Trip pace radiogroup with the saved value selected.
    expect(q('searchPanel.pace-relaxed')).not.toBeNull()
    expect(q('searchPanel.pace-balanced')).not.toBeNull()
    expect(q('searchPanel.pace-packed')).not.toBeNull()
    expect(q('searchPanel.pace-relaxed').getAttribute('aria-checked')).toBe('true')
  })

  it('submits destinations, destination_nights, serendipity and pace back', async () => {
    await mount(SD())
    await act(async () => { q('searchPanel.pace-packed').click() })
    await setRange(q('searchPanel.serendipity'), 0.9)
    await submit()
    const sent = lastUpdate()
    expect(sent.destinations).toEqual(['Osaka', 'Tokyo'])
    expect(sent.destination_nights).toEqual([3, null])
    expect(sent.serendipity).toBe(0.9)
    expect(sent.pace).toBe('packed')
  })

  it('sends null destinations when every stop is cleared', async () => {
    await mount(SD({ destinations: null, destination_nights: null }))
    expect(q('searchPanel.stop-nights')).toBeNull() // no stop rows
    await submit()
    expect(lastUpdate().destinations).toBeNull()
    expect(lastUpdate().destination_nights).toBeNull()
  })
})
