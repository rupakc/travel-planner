// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k, d) => d || k }) }))

import BookingReview from './BookingReview'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const PREVIEW = {
  flights: [{ origin: 'LHR', destination: 'JFK', airline: 'BA', flight_number: 'BA 432', depart_at: '2026-04-01T09:15', confirmation: 'ABC123', price_amount: 540, price_currency: 'USD' }],
  stays: [{ name: 'Hotel Gansevoort', city: 'New York', check_in: '2026-04-01', check_out: '2026-04-05', price_amount: 1200, price_currency: 'USD' }],
  ground: [{ kind: 'car', provider: 'Hertz', detail: 'Compact' }],
}

describe('BookingReview', () => {
  let container, root
  const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
  const qa = (tid) => container.querySelectorAll(`[data-tid="${tid}"]`)
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('renders a card per flight, stay and ground item', () => {
    act(() => root.render(<BookingReview preview={PREVIEW} onPlanTrip={() => {}} onStartOver={() => {}} />))
    expect(qa('booking.flight')).toHaveLength(1)
    expect(qa('booking.stay')).toHaveLength(1)
    expect(qa('booking.ground-item')).toHaveLength(1)
    expect(container.textContent).toContain('JFK')
    expect(container.textContent).toContain('Hotel Gansevoort')
    expect(container.textContent).toContain('ABC123') // confirmation shown
  })

  it('plan button passes the derived trip', () => {
    const onPlanTrip = vi.fn()
    act(() => root.render(<BookingReview preview={PREVIEW} onPlanTrip={onPlanTrip} onStartOver={() => {}} />))
    act(() => q('booking.plan-trip').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    // one-way flight leaves the return open; the hotel checkout fills it
    expect(onPlanTrip).toHaveBeenCalledWith({ origin: 'LHR', destination: 'JFK', departure_date: '2026-04-01', return_date: '2026-04-05' })
  })

  it('disables plan when no destination can be derived', () => {
    act(() => root.render(<BookingReview preview={{ flights: [], stays: [], ground: [] }} onPlanTrip={() => {}} onStartOver={() => {}} />))
    expect(q('booking.plan-trip').disabled).toBe(true)
  })

  it('start over fires its callback', () => {
    const onStartOver = vi.fn()
    act(() => root.render(<BookingReview preview={PREVIEW} onPlanTrip={() => {}} onStartOver={onStartOver} />))
    act(() => q('booking.start-over').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onStartOver).toHaveBeenCalled()
  })
})
