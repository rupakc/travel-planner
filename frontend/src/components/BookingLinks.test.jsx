// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

import BookingLinks from './BookingLinks'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const TRIP = { origin: 'JFK', destination: 'Lisbon', departure_date: '2027-04-01', return_date: '2027-04-08', num_travelers: 2 }

describe('BookingLinks', () => {
  let container, root
  const render = (props) => act(() => root.render(<BookingLinks {...props} />))
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('renders grouped outbound links that open safely in a new tab', () => {
    render({ trip: TRIP })
    const links = [...container.querySelectorAll('a[data-tid^="booking.link."]')]
    const providers = links.map((a) => a.getAttribute('data-tid'))
    expect(providers).toContain('booking.link.google_flights')
    expect(providers).toContain('booking.link.skyscanner')
    expect(providers).toContain('booking.link.booking')
    expect(providers).toContain('booking.link.viator')
    for (const a of links) {
      expect(a.getAttribute('href').startsWith('https://')).toBe(true)
      expect(a.getAttribute('target')).toBe('_blank')
      expect(a.getAttribute('rel')).toContain('noopener')
    }
  })

  it('renders nothing when no booking link applies', () => {
    render({ trip: { num_travelers: 2 } }) // no origin/destination/dates
    expect(container.querySelector('[data-tid="booking.links"]')).toBeNull()
  })

  it('renders nothing without a trip', () => {
    render({ trip: null })
    expect(container.firstChild).toBeNull()
  })

  it('uses the first destination for a multi-city trip', () => {
    render({ trip: { ...TRIP, destinations: ['Porto', 'Madrid'], destination: undefined } })
    const booking = container.querySelector('a[data-tid="booking.link.booking"]')
    expect(booking.getAttribute('href')).toContain('ss=Porto')
  })
})
