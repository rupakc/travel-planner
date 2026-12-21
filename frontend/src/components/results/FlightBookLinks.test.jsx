// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { FlightBookButton, FlightCompareLinks, safeHttpUrl, providerOfUrl, primaryBooking } from './FlightBookLinks'
import { FlightsSection } from '../../pages/ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const GF = 'https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK%20on%202027-04-01%20through%202027-04-08&hl=en'
const GF_OW = 'https://www.google.com/travel/flights?q=Flights%20to%20NRT%20from%20JFK%20on%202027-04-01%20oneway&hl=en'
const SKY = 'https://www.skyscanner.com/transport/flights/jfk/nrt/270401/270408/?adultsv2=2'
const KAYAK = 'https://www.kayak.com/flights/JFK-NRT/2027-04-01/2027-04-08?sort=bestflight_a'
const LINKS = [
  { provider: 'google_flights', label: 'Google Flights', url: GF },
  { provider: 'skyscanner', label: 'Skyscanner', url: SKY },
  { provider: 'kayak', label: 'Kayak', url: KAYAK },
]
const leg = (n) => ({ airline: 'Air', flight_number: n, origin: 'JFK', destination: 'NRT', stops: 0, duration_minutes: 600 })
const emptySel = { flight: null, flights: [], hotel: null, activities: [], places_to_see: [] }

let container, root
beforeEach(() => {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
})
const render = (el) => act(() => root.render(el))

describe('helpers', () => {
  it('accepts only absolute http(s) URLs', () => {
    expect(safeHttpUrl(GF)).toBe(GF)
    expect(safeHttpUrl('  https://kayak.com/x ')).toBe('https://kayak.com/x')
    expect(safeHttpUrl('javascript:alert(1)')).toBeNull()
    expect(safeHttpUrl('data:text/html,hi')).toBeNull()
    expect(safeHttpUrl('//evil.example/x')).toBeNull()
    expect(safeHttpUrl(null)).toBeNull()
  })
  it('recognises providers by host', () => {
    expect(providerOfUrl(GF)).toBe('google_flights')
    expect(providerOfUrl(SKY)).toBe('skyscanner')
    expect(providerOfUrl(KAYAK)).toBe('kayak')
    expect(providerOfUrl('https://www.google.com/search?q=x')).toBeNull()
    expect(providerOfUrl('https://google.com.evil.example/flights')).toBeNull()
  })
  it('falls back to the Google Flights booking link when booking_url is unsafe', () => {
    expect(primaryBooking({ booking_url: 'javascript:x', booking_links: LINKS }).url).toBe(GF)
    expect(primaryBooking({ booking_url: 'javascript:x' })).toBeNull()
  })
})

describe('FlightBookButton / FlightCompareLinks', () => {
  it('opens the route + dates deep link in a new tab with the provider label', () => {
    render(<FlightBookButton flight={{ booking_url: GF, booking_links: LINKS }} tid="t" />)
    const a = container.querySelector('a')
    expect(a.getAttribute('href')).toBe(GF)
    expect(a.getAttribute('target')).toBe('_blank')
    expect(a.getAttribute('rel')).toBe('noopener noreferrer')
    expect(a.textContent).toContain('Book')
    expect(a.textContent).toContain('on Google Flights')
  })
  it('renders nothing for an unsafe URL', () => {
    render(<FlightBookButton flight={{ booking_url: 'javascript:alert(1)' }} tid="t" />)
    expect(container.querySelector('a')).toBeNull()
  })
  it('lists the other providers, not the primary, and drops unsafe ones', () => {
    render(<FlightCompareLinks flight={{ booking_url: GF, booking_links: [...LINKS, { provider: 'x', label: 'Evil', url: 'javascript:alert(1)' }] }} />)
    const hrefs = [...container.querySelectorAll('a')].map(a => a.getAttribute('href'))
    expect(hrefs).toEqual([SKY, KAYAK])
    expect(container.textContent).toContain('Compare on')
    expect(container.textContent).not.toContain('Evil')
  })
  it('renders no compare row for an older backend without booking_links', () => {
    render(<FlightCompareLinks flight={{ booking_url: GF }} />)
    expect(container.innerHTML).toBe('')
  })
})

describe('FlightsSection booking + one-way', () => {
  it('round-trip card: Book opens booking_url, compare row present', () => {
    render(<FlightsSection data={{ results: [{ price_usd: 800, outbound: leg('1'), return: leg('2'), booking_url: GF, booking_links: LINKS }] }} selections={emptySel} onSelect={() => {}} />)
    const book = container.querySelector('[data-tid="results.flight.book-this"]')
    expect(book.getAttribute('href')).toBe(GF)
    expect(book.getAttribute('target')).toBe('_blank')
    expect([...container.querySelectorAll('[data-tid="results.flight.compare"]')].map(a => a.getAttribute('href'))).toEqual([SKY, KAYAK])
    expect(container.textContent).toContain('Return')
  })
  it('one-way: outbound only with a One-way chip, never a return block', () => {
    render(<FlightsSection data={{ results: [{ price_usd: 400, trip_type: 'one_way', outbound: leg('1'), return: leg('2'), booking_url: GF_OW }] }} selections={emptySel} onSelect={() => {}} />)
    expect(container.textContent).toContain('One-way')
    expect(container.textContent).not.toContain('Return')
    expect(container.querySelector('[data-tid="results.flight.book-this"]').getAttribute('href')).toBe(GF_OW)
  })
  it('results without a return leg are treated as one-way', () => {
    render(<FlightsSection data={{ results: [{ price_usd: 400, outbound: leg('1'), booking_url: GF_OW }] }} selections={emptySel} onSelect={() => {}} />)
    expect(container.textContent).toContain('One-way')
    expect(container.textContent).not.toContain('Return')
  })
  it('blocks an unsafe booking_url', () => {
    render(<FlightsSection data={{ results: [{ price_usd: 400, outbound: leg('1'), return: leg('2'), booking_url: 'javascript:alert(1)' }] }} selections={emptySel} onSelect={() => {}} />)
    expect(container.querySelector('[data-tid="results.flight.book-this"]')).toBeNull()
    expect(container.innerHTML).not.toContain('javascript:')
  })
  it('multi-city legs get their own deep link', () => {
    const legs = [{ from: 'New York', to: 'Tokyo', date: '2027-04-01', results: [{ price_usd: 500, outbound: leg('1'), booking_url: GF_OW, booking_links: LINKS }] }]
    render(<FlightsSection data={{ legs }} selections={emptySel} onSelect={() => {}} />)
    expect(container.querySelector('[data-tid="results.flight.book"]').getAttribute('href')).toBe(GF_OW)
  })
  it('legacy table: icon Book link opens booking_url', () => {
    render(<FlightsSection data={{ results: [{ airline: 'Air', price_usd: 300, stops: 0, booking_url: GF }] }} selections={emptySel} onSelect={() => {}} />)
    expect(container.querySelector('[data-tid="results.flight.book-link"]').getAttribute('href')).toBe(GF)
  })
})
