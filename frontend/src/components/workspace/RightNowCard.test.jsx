// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

import RightNowCard from './RightNowCard'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const ITIN = {
  days: [
    { day_number: 1, slots: [
      { time_of_day: 'morning', activity: 'Senso-ji', location: 'Asakusa', lat: 35.71, lng: 139.79 },
      { time_of_day: 'afternoon', activity: 'Shibuya Crossing', location: 'Shibuya' },
    ] },
  ],
}
const SEARCH = { departure_date: '2026-12-16', return_date: '2026-12-20' }

describe('RightNowCard', () => {
  let container, root
  const render = (props) => act(() => root.render(<RightNowCard {...props} />))
  const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('during the trip shows the current stop and a Maps link', () => {
    render({ itinerary: ITIN, searchData: SEARCH, now: new Date(2026, 11, 16, 10, 0) }) // day 1, morning
    const card = q('workspace.right-now')
    expect(card).toBeTruthy()
    expect(card.textContent).toContain('Senso-ji')
    expect(card.textContent).toContain('Shibuya Crossing') // up next
    expect(q('workspace.now.maps').getAttribute('href')).toBe('https://www.google.com/maps/search/?api=1&query=35.71,139.79')
  })

  it('renders nothing before the trip starts', () => {
    render({ itinerary: ITIN, searchData: SEARCH, now: new Date(2026, 11, 10, 10, 0) })
    expect(q('workspace.right-now')).toBeNull()
  })

  it('renders nothing after the trip ends', () => {
    render({ itinerary: ITIN, searchData: SEARCH, now: new Date(2026, 11, 25, 10, 0) })
    expect(q('workspace.right-now')).toBeNull()
  })

  it('shows the empty-state message when the active day has no matching slots', () => {
    render({ itinerary: { days: [{ day_number: 1, slots: [] }] }, searchData: SEARCH, now: new Date(2026, 11, 16, 10, 0) })
    expect(q('workspace.right-now')).toBeTruthy()
    expect(q('workspace.now.maps')).toBeNull()
  })

  it('renders nothing without a departure date', () => {
    render({ itinerary: ITIN, searchData: {}, now: new Date(2026, 11, 16, 10, 0) })
    expect(q('workspace.right-now')).toBeNull()
  })
})
