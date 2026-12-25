// @vitest-environment jsdom
// Preferences: trip type + carbon footprint dial defaults (load and save).
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

const auth = { token: 't', refreshPreferences: vi.fn(), user: { username: 'jane' }, setUserEmail: vi.fn() }
vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }))
vi.mock('../context/AlertsContext', () => ({ useAlerts: () => ({ caps: { email: false } }) }))
vi.mock('../components/alerts/AlertEmailField', () => ({ default: () => null }))
vi.mock('../components/ConsentPrompt', () => ({ PrivacySwitch: () => null }))
vi.mock('../components/ui/ThemeToggle', () => ({ default: () => null }))
vi.mock('../components/ui/LanguagePicker', () => ({ default: () => null }))
vi.mock('../theme/ThemeContext', () => ({ useTheme: () => ({ theme: 'light' }) }))

import PreferencesPage from './PreferencesPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root, fetchMock
const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)

const basePrefs = {
  budget_category: 'medium', nationality: '', current_residence: '', residence_permits: [], existing_visas: [],
  interests: [], num_travelers: 1, adults: 1, children: 0, seniors: 0, infants: 0, accessibility_needs: [],
}

async function mount(getBody) {
  fetchMock = vi.fn((url, opts) => {
    if (opts?.method === 'PUT') return Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(opts.body)) })
    if (url === '/api/preferences') return Promise.resolve({ ok: true, json: () => Promise.resolve(getBody) })
    return Promise.resolve({ ok: false, json: () => Promise.resolve({}) })
  })
  vi.stubGlobal('fetch', fetchMock)
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
  await act(async () => root.render(<PreferencesPage />))
  await act(async () => { await Promise.resolve() })
}
const savedBody = () => JSON.parse(fetchMock.mock.calls.find(([, o]) => o?.method === 'PUT')[1].body)

beforeEach(() => { auth.refreshPreferences.mockClear() })
afterEach(() => { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals() })

describe('Preferences — trip defaults', () => {
  it('older servers (no fields): shows round trip + balanced and saves them', async () => {
    await mount(basePrefs)
    expect(q('prefs.trip-type-round-trip').checked).toBe(true)
    expect(q('prefs.carbon-appetite').value).toBe('0.5')
    await act(async () => q('prefs.save').click())
    expect(savedBody()).toMatchObject({ trip_type: 'round_trip', carbon_appetite: 0.5 })
  })

  it('loads stored values, edits and saves them', async () => {
    await mount({ ...basePrefs, trip_type: 'one_way', carbon_appetite: 0.2 })
    expect(q('prefs.trip-type-one-way').checked).toBe(true)
    expect(q('prefs.carbon-appetite').value).toBe('0.2')
    await act(async () => q('prefs.trip-type-round-trip').click())
    const dial = q('prefs.carbon-appetite')
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(dial, '0.75')
      dial.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await act(async () => q('prefs.save').click())
    expect(savedBody()).toMatchObject({ trip_type: 'round_trip', carbon_appetite: 0.75 })
    expect(auth.refreshPreferences).toHaveBeenCalled()
  })
})

describe('Preferences — spending style', () => {
  it('is called a spending style and says it is a hint, not an amount', async () => {
    await mount({ ...basePrefs, budget_category: 'high' })
    const helpText = q('prefs.budget-help').textContent
    expect(helpText).toBe('A hint for the kind of stays, food and activities we suggest. It is not an amount of money: you set a budget on each search, for the whole trip and everyone travelling.')
    expect(container.textContent).toContain('Your usual spending style')
    expect(container.textContent).not.toContain('Budget Category')
    // no amount beside any of the three styles
    for (const style of ['low', 'medium', 'high']) expect(q(`prefs.budget-${style}`).textContent).not.toMatch(/[$0-9]/)
    await act(async () => q('prefs.budget-low').click())
    await act(async () => q('prefs.save').click())
    expect(savedBody().budget_category).toBe('low')
  })
})
