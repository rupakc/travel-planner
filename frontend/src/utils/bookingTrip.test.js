import { describe, it, expect } from 'vitest'
import { bookingDate, tripFromBooking } from './bookingTrip'

describe('bookingDate', () => {
  it('extracts a date from an ISO datetime', () => {
    expect(bookingDate('2026-04-01T09:15')).toBe('2026-04-01')
    expect(bookingDate('2026-04-01')).toBe('2026-04-01')
  })
  it('returns empty for junk', () => {
    expect(bookingDate('next Tuesday')).toBe('')
    expect(bookingDate(null)).toBe('')
    expect(bookingDate(42)).toBe('')
  })
})

describe('tripFromBooking', () => {
  it('derives origin/destination/dates from flights (round trip)', () => {
    const t = tripFromBooking({
      flights: [
        { origin: 'LHR', destination: 'JFK', depart_at: '2026-04-01T09:15' },
        { origin: 'JFK', destination: 'LHR', depart_at: '2026-04-08T18:00' },
      ],
    })
    expect(t).toEqual({ origin: 'LHR', destination: 'JFK', departure_date: '2026-04-01', return_date: '2026-04-08' })
  })

  it('leaves return open for a one-way flight', () => {
    const t = tripFromBooking({ flights: [{ origin: 'LHR', destination: 'JFK', depart_at: '2026-04-01' }] })
    expect(t.return_date).toBe('')
    expect(t.destination).toBe('JFK')
  })

  it('falls back to stays for destination and dates', () => {
    const t = tripFromBooking({
      flights: [],
      stays: [{ city: 'New York', check_in: '2026-04-01', check_out: '2026-04-05' }],
    })
    expect(t.destination).toBe('New York')
    expect(t.departure_date).toBe('2026-04-01')
    expect(t.return_date).toBe('2026-04-05')
  })

  it('fills a flight gap (return) from the last stay checkout', () => {
    const t = tripFromBooking({
      flights: [{ origin: 'LHR', destination: 'JFK', depart_at: '2026-04-01' }],
      stays: [{ city: 'New York', check_in: '2026-04-01', check_out: '2026-04-06' }],
    })
    expect(t.destination).toBe('JFK') // flight wins
    expect(t.return_date).toBe('2026-04-06') // stay fills the open return
  })

  it('is safe on an empty or garbage preview', () => {
    expect(tripFromBooking({})).toEqual({ origin: '', destination: '', departure_date: '', return_date: '' })
    expect(tripFromBooking(null)).toEqual({ origin: '', destination: '', departure_date: '', return_date: '' })
  })
})
