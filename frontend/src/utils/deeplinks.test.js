import { describe, it, expect } from 'vitest'
import {
  googleFlightsUrl,
  skyscannerFlightsUrl,
  bookingHotelsUrl,
  viatorUrl,
  bookingLinks,
} from './deeplinks'

describe('googleFlightsUrl', () => {
  it('builds a text-query URL with origin, destination and date', () => {
    const u = googleFlightsUrl({ origin: 'NYC', destination: 'Tokyo', departureDate: '2027-04-01' })
    expect(u.startsWith('https://www.google.com/travel/flights?q=')).toBe(true)
    const q = decodeURIComponent(u.split('q=')[1])
    expect(q).toBe('Flights from NYC to Tokyo on 2027-04-01')
  })
  it('includes return date and adults>1', () => {
    const q = decodeURIComponent(googleFlightsUrl({ origin: 'NYC', destination: 'Paris', departureDate: '2027-04-01', returnDate: '2027-04-08', adults: 3 }).split('q=')[1])
    expect(q).toBe('Flights from NYC to Paris on 2027-04-01 returning 2027-04-08 for 3 adults')
  })
  it('encodes spaces and special characters', () => {
    const u = googleFlightsUrl({ origin: 'New York', destination: 'São Paulo', departureDate: '2027-04-01' })
    expect(u).not.toMatch(/ /)
    expect(u).toContain('S%C3%A3o%20Paulo')
  })
  it('returns null when required inputs are missing', () => {
    expect(googleFlightsUrl({ origin: 'NYC', destination: 'Tokyo' })).toBeNull()
    expect(googleFlightsUrl({})).toBeNull()
  })
})

describe('skyscannerFlightsUrl', () => {
  it('uses lowercased codes and YYMMDD dates, one-way (no trailing return segment)', () => {
    expect(skyscannerFlightsUrl({ origin: 'JFK', destination: 'NRT', departureDate: '2027-04-01' }))
      .toBe('https://www.skyscanner.net/transport/flights/jfk/nrt/270401/')
  })
  it('adds the return segment for round trips', () => {
    expect(skyscannerFlightsUrl({ origin: 'JFK', destination: 'CDG', departureDate: '2027-04-01', returnDate: '2027-04-08' }))
      .toBe('https://www.skyscanner.net/transport/flights/jfk/cdg/270401/270408/')
  })
  it('returns null on an unparseable departure date', () => {
    expect(skyscannerFlightsUrl({ origin: 'JFK', destination: 'NRT', departureDate: 'soon' })).toBeNull()
  })
  it('returns null without required inputs', () => {
    expect(skyscannerFlightsUrl({ origin: 'JFK', departureDate: '2027-04-01' })).toBeNull()
  })
})

describe('bookingHotelsUrl', () => {
  it('builds a pre-filled search URL with all params', () => {
    const u = bookingHotelsUrl({ city: 'Tokyo', checkIn: '2027-04-01', checkOut: '2027-04-08', adults: 2, rooms: 1, children: 1 })
    expect(u).toContain('ss=Tokyo')
    expect(u).toContain('checkin=2027-04-01')
    expect(u).toContain('checkout=2027-04-08')
    expect(u).toContain('group_adults=2')
    expect(u).toContain('no_rooms=1')
    expect(u).toContain('group_children=1')
  })
  it('encodes multi-word / unicode cities', () => {
    expect(bookingHotelsUrl({ city: 'São Paulo', checkIn: '2027-04-01', checkOut: '2027-04-08' }))
      .toContain('ss=S%C3%A3o%20Paulo')
  })
  it('defaults adults/rooms/children', () => {
    const u = bookingHotelsUrl({ city: 'Rome', checkIn: '2027-04-01', checkOut: '2027-04-04' })
    expect(u).toContain('group_adults=2')
    expect(u).toContain('no_rooms=1')
    expect(u).toContain('group_children=0')
  })
  it('returns null without required inputs', () => {
    expect(bookingHotelsUrl({ city: 'Rome', checkIn: '2027-04-01' })).toBeNull()
  })
})

describe('viatorUrl', () => {
  it('encodes the query into the search path', () => {
    expect(viatorUrl({ query: 'Tokyo' })).toBe('https://www.viator.com/search/Tokyo')
    expect(viatorUrl({ query: 'São Paulo' })).toBe('https://www.viator.com/search/S%C3%A3o%20Paulo')
  })
  it('returns null for empty/whitespace query', () => {
    expect(viatorUrl({ query: '   ' })).toBeNull()
    expect(viatorUrl({})).toBeNull()
  })
})

describe('bookingLinks', () => {
  it('returns flights + hotels + activities for a complete trip', () => {
    const links = bookingLinks({ origin: 'JFK', destination: 'NRT', departureDate: '2027-04-01', returnDate: '2027-04-08', city: 'Tokyo' })
    const kinds = links.map((l) => l.kind)
    expect(kinds).toContain('flights')
    expect(kinds).toContain('hotels')
    expect(kinds).toContain('activities')
    expect(links.filter((l) => l.kind === 'flights')).toHaveLength(2) // Google + Skyscanner
    for (const l of links) {
      expect(l.url.startsWith('https://')).toBe(true)
      expect(typeof l.provider).toBe('string')
      expect(typeof l.label).toBe('string')
    }
  })
  it('omits flight links when flight inputs are missing', () => {
    const links = bookingLinks({ city: 'Tokyo', departureDate: '2027-04-01', returnDate: '2027-04-08' })
    expect(links.every((l) => l.kind !== 'flights')).toBe(true)
    // hotels still present (city + dates), activities present (city)
    expect(links.some((l) => l.kind === 'hotels')).toBe(true)
    expect(links.some((l) => l.kind === 'activities')).toBe(true)
  })
  it('falls back to destination for hotel city / activity query', () => {
    const links = bookingLinks({ origin: 'JFK', destination: 'Lisbon', departureDate: '2027-04-01', returnDate: '2027-04-08' })
    expect(links.find((l) => l.kind === 'hotels').url).toContain('ss=Lisbon')
    expect(links.find((l) => l.kind === 'activities').url).toContain('/search/Lisbon')
  })
  it('returns an empty array for an empty trip', () => {
    expect(bookingLinks({})).toEqual([])
  })
})
