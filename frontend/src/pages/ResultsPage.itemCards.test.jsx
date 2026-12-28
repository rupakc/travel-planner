// @vitest-environment jsdom
// Batch 3 (#4, #5/#6, #7, #13): per-item verified chips, hero images, complete
// About text in the detail modal, flight booking links and the Visa /
// Emergency trust badges — plus old-backend payloads staying badge-free.
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import {
  HotelsSection, ActivitiesSection, PlacesToSeeSection, EventsSection, FlightsSection,
  EmergencyCardSection, SectionHeader, GastronomySection,
} from './ResultsPage'
import WalkingToursSection from '../components/WalkingToursSection'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const VER = {
  status: 'verified', passed: 2, total: 3,
  verifiers: [
    { id: 'link', label: 'Own website', status: 'pass', detail: 'HTTP 200', url: 'https://example.org/' },
    { id: 'web_search', label: 'Web search', status: 'pass', detail: 'Matches', url: null },
    { id: 'ai_crosscheck', label: 'AI cross-check', status: 'info', detail: 'Consistent', url: null },
  ],
}
const IMG = { url: 'https://upload.wikimedia.org/x.jpg', source: 'wikimedia', alt: 'Photo', attribution: 'Jane', license: 'CC BY-SA 4.0', page_url: 'https://commons.wikimedia.org/wiki/File:x.jpg' }
const LONG = Array.from({ length: 40 }, (_, i) => `Detail sentence ${i + 1}.`).join(' ') + ' FINAL-WORD'

let container, root
beforeEach(async () => {
  await i18n.changeLanguage('en')
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
})
const render = (ui) => act(() => root.render(ui))
const chips = () => [...container.querySelectorAll('[data-tid="results.item.verified"]')]
const heroes = () => container.querySelectorAll('[data-testid="item-hero"]')
const dialog = () => document.body.querySelector('[role="dialog"][aria-modal="true"]')
const props = { selections: { activities: [], places_to_see: [], events: [], gastronomy: [], hotel: null, flight: null, walking_tours: [] }, onSelect: () => {} }

describe('result cards: hero + per-item verification', () => {
  it.each([
    ['activity', (items) => <ActivitiesSection data={{ results: items }} {...props} destination="Lisbon" />, { name: 'Tram 28', category: 'culture', description: 'd' }],
    ['place', (items) => <PlacesToSeeSection data={{ results: items }} {...props} destination="Lisbon" />, { name: 'Belem Tower', description: 'd' }],
    ['event', (items) => <EventsSection data={{ results: items }} {...props} destination="Lisbon" />, { name: 'Fado Night', category: 'music', description: 'd' }],
    ['gastronomy', (items) => <GastronomySection data={{ results: items }} {...props} destination="Lisbon" />, { name: 'Taberna', kind: 'restaurant', cuisine: 'Portuguese', description: 'd' }],
  ])('%s cards show a real-image hero and a positive-only per-item chip (verified item 1 only, not unverified item 2)', (_k, make, base) => {
    render(make([{ ...base, verification: VER, image: IMG }, { ...base, name: `${base.name} 2`, verification: { status: 'unverified', passed: 0, total: 2, verifiers: [] } }]))
    // Only the item with a real image shows a hero; the imageless one shows none.
    expect(heroes().length).toBe(1)
    expect(container.querySelector('[data-testid="item-hero"] img').getAttribute('src')).toBe(IMG.url)
    // Positive-only per-item chips: the verified item shows one, the unverified one shows none.
    expect(chips()).toHaveLength(1)
    expect(chips()[0].getAttribute('data-status')).toBe('verified')
  })

  it.each([
    ['activity', (items) => <ActivitiesSection data={{ results: items }} {...props} />, { name: 'A', category: 'food', description: 'd' }],
    ['place', (items) => <PlacesToSeeSection data={{ results: items }} {...props} />, { name: 'P', description: 'd' }],
    ['event', (items) => <EventsSection data={{ results: items }} {...props} />, { name: 'E', category: 'music', description: 'd' }],
    ['gastronomy', (items) => <GastronomySection data={{ results: items }} {...props} />, { name: 'G', kind: 'restaurant', cuisine: 'Thai', description: 'd' }],
  ])('%s cards without a real image render no hero and no chip (item 1: no placeholders/illustrations)', (_k, make, base) => {
    render(make([base]))
    expect(chips()).toHaveLength(0)
    expect(heroes()).toHaveLength(0)
    expect(container.querySelector('[data-testid="item-hero-illustration"]')).toBeNull()
  })

  it('hotel cards get a hero', () => {
    render(<HotelsSection data={{ results: [{ name: 'Hotel A', price_per_night_usd: 120, image: IMG }] }} {...props} searchData={{ destination: 'Lisbon' }} />)
    expect(heroes().length).toBe(1)
  })

  it('flight cards show the item chip; the modal lists booking links', () => {
    const f = {
      price_usd: 640, trip_type: 'round_trip', verification: VER,
      outbound: { airline: 'TAP', departure_time: '10:00', arrival_time: '20:00', stops: 0 },
      return: { airline: 'TAP', departure_time: '09:00', arrival_time: '13:00', stops: 0 },
      booking_url: 'https://www.google.com/travel/flights?q=Flights%20to%20LIS%20from%20JFK%20on%202026-04-01%20through%202026-04-08&hl=en',
      booking_links: [
        { provider: 'google_flights', label: 'Google Flights', url: 'https://www.google.com/travel/flights?q=Flights%20to%20LIS%20from%20JFK%20on%202026-04-01%20through%202026-04-08&hl=en' },
        { provider: 'skyscanner', label: 'Skyscanner', url: 'https://www.skyscanner.com/transport/flights/jfk/lis/260401/260408/?adultsv2=1' },
        { provider: 'kayak', label: 'Kayak', url: 'https://www.kayak.com/flights/JFK-LIS/2026-04-01/2026-04-08?sort=bestflight_a' },
      ],
    }
    render(<FlightsSection data={{ results: [f] }} {...props} onLayover={() => {}} />)
    expect(chips()).toHaveLength(1)
    expect(chips()[0].getAttribute('data-status')).toBe('verified')
    act(() => container.querySelector('[data-tid="results.flight.details"]').click())
    const links = [...dialog().querySelectorAll('[data-tid="modal.booking-link"]')].map((a) => a.getAttribute('data-provider'))
    expect(links).toEqual(['google_flights', 'skyscanner', 'kayak'])
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })
})

describe('detail modal About text (#5, #6)', () => {
  it('events: About shows `about` (not the card copy) in full', () => {
    const ev = { name: 'Fado Night', category: 'music', description: 'Short card text.', about: LONG }
    render(<EventsSection data={{ results: [ev] }} {...props} />)
    act(() => container.querySelector('[data-tid="results.event.details"]').click())
    const text = dialog().textContent
    expect(text).toContain('FINAL-WORD')
    expect(text).toContain('Detail sentence 40.')
    expect(text).not.toContain('Short card text.')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })

  it('events: falls back to description when `about` is absent', () => {
    render(<EventsSection data={{ results: [{ name: 'E', category: 'music', description: 'Only the card text.' }] }} {...props} />)
    act(() => container.querySelector('[data-tid="results.event.details"]').click())
    expect(dialog().textContent).toContain('Only the card text.')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })

  it('walking tours: About prefers `about`, then the full description — never truncated', () => {
    const tour = { name: 'Old Town Walk', provider: 'GuruWalk', url: 'https://www.guruwalk.com/x', description: 'Card description.', about: LONG }
    render(<WalkingToursSection data={{ results: [tour] }} {...props} />)
    act(() => container.querySelector('[data-tid="results.tour.details"]').click())
    expect(dialog().textContent).toContain('FINAL-WORD')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
    render(<WalkingToursSection data={{ results: [{ ...tour, about: undefined, description: LONG }] }} {...props} />)
    act(() => container.querySelector('[data-tid="results.tour.details"]').click())
    const about = [...dialog().querySelectorAll('p')].find((p) => p.textContent.startsWith('Detail sentence 1.'))
    expect(about.textContent).toBe(LONG)
    expect(about.className).not.toMatch(/line-clamp|truncate/)
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })
})

describe('walking tour with only an AI reason', () => {
  it('labels the reason as a summary, not as About', () => {
    render(<WalkingToursSection data={{ results: [{ name: 'W', provider: 'GuruWalk', url: 'https://www.guruwalk.com/y', reason: 'Great intro to the city.' }] }} {...props} />)
    act(() => container.querySelector('[data-tid="results.tour.details"]').click())
    const h3s = [...dialog().querySelectorAll('h3')].map((h) => h.textContent)
    expect(h3s).toContain('Why we picked it')
    expect(h3s).not.toContain('About')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })
})

describe('Logistics & Wallet trust badges (#13)', () => {
  // Positive-only section headers (new rule): an unverified / partial / conflict
  // section shows NO header chip — only a verified or official one does.
  it.each(['visa', 'emergency_card', 'tips'])('%s header shows no chip when not verified', (agent) => {
    render(<SectionHeader agent={agent} status="done" isOpen onToggle={() => {}} verification={{ level: 'unverified', label: 'Not confirmed', summary: 's', checks: [], rules: 2 }} />)
    expect(container.querySelector('[data-tid="verification.badge"]')).toBeNull()
  })

  it('a verified header shows the Verified chip; a partial/unverified one shows none', () => {
    render(<SectionHeader agent="activities" status="done" isOpen onToggle={() => {}} verification={{ level: 'verified', label: 'Verified', checks: [], rules: 2 }} />)
    const badge = container.querySelector('[data-tid="verification.badge"]')
    expect(badge).not.toBeNull()
    expect(badge.textContent).toBe('Verified')
    render(<SectionHeader agent="activities" status="done" isOpen onToggle={() => {}} verification={{ level: 'partial', label: 'Partly verified', checks: [], rules: 2 }} />)
    expect(container.querySelector('[data-tid="verification.badge"]')).toBeNull()
  })

  it('an official header shows the Official chip', () => {
    render(<SectionHeader agent="visa" status="done" isOpen onToggle={() => {}} verification={{ level: 'verified', label: 'Verified', authority: 'official', as_of: '2026-11-02', checks: [], rules: 2 }} />)
    const badge = container.querySelector('[data-tid="verification.badge"]')
    expect(badge).not.toBeNull()
    expect(badge.textContent).toContain('Official')
  })

  it('emergency numbers no longer carry per-number chips (item 2: header-only)', () => {
    const data = {
      emergency_numbers: { police: '112', ambulance: '112', fire: '112' },
      verified_by: {
        police: [{ label: 'Government portal', status: 'pass', url: 'https://www.gov.pt/' }, { label: 'Reference table', status: 'pass' }],
        ambulance: [{ label: 'Government portal', status: 'pass' }],
      },
    }
    render(<EmergencyCardSection data={data} status="done" />)
    // The numbers still render; verification moved entirely to the section header.
    expect(container.querySelector('[data-testid="emergency-number-police"]')).not.toBeNull()
    expect(chips()).toHaveLength(0)
  })
})

describe('What\'s On: every event links a source (constitution)', () => {
  const linkIn = (container, tid) => container.querySelector(`[data-tid="${tid}"]`)

  it('an event with its own url links to it, labelled Tickets', async () => {
    const ev = { name: 'Fado Night', category: 'music', description: 'd', url: 'https://tickets.example/fado' }
    await render(<EventsSection data={{ results: [ev] }} {...props} destination="Lisbon" />)
    const a = linkIn(container, 'results.event.book')
    expect(a.getAttribute('href')).toBe('https://tickets.example/fado')
    expect(a.textContent).toContain('Tickets')
  })

  it('an event with only a verifier-found source_url links to it, labelled More info', async () => {
    const ev = { name: 'Fado Night', category: 'music', description: 'd', source_url: 'https://visitlisboa.example/fado' }
    await render(<EventsSection data={{ results: [ev] }} {...props} destination="Lisbon" />)
    const a = linkIn(container, 'results.event.book')
    expect(a.getAttribute('href')).toBe('https://visitlisboa.example/fado')
    expect(a.textContent.toLowerCase()).toContain('more info')
  })

  it('an event with no link gets a labelled web-search fallback (never source-less)', async () => {
    const ev = { name: 'Fado Night', category: 'music', description: 'd' }
    await render(<EventsSection data={{ results: [ev] }} {...props} destination="Lisbon" />)
    const a = linkIn(container, 'results.event.book')
    expect(a.getAttribute('href')).toContain('google.com/search')
    expect(a.getAttribute('href')).toContain(encodeURIComponent('Fado Night'))
    expect(a.textContent.toLowerCase()).toContain('find online')
  })

  it('a "Plan around these" disruption also gets a linked source', async () => {
    const ev = { name: 'Transit Strike', category: 'other', description: 'd', impact: 'consider' }
    await render(<EventsSection data={{ results: [ev] }} {...props} destination="Lisbon" />)
    const a = linkIn(container, 'results.event.disruption-source')
    expect(a).not.toBeNull()
    expect(a.getAttribute('href')).toContain('google.com/search')
    expect(a.getAttribute('href')).toContain(encodeURIComponent('Transit Strike'))
  })
})
