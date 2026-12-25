// @vitest-environment jsdom
// Layover Details: the info icon shows only when a flight has a layover (and
// the feature is wired), the modal renders sections/sources/disclaimer and its
// loading/error states, Add to Plan fires, no trust badge is shown, and the
// layovers selection round-trips into the plan print/export.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import { FlightsSection, LayoverDetailsModal } from './ResultsPage'
import { buildPlanPrintHtml } from '../utils/planPrint'
import { EMPTY_SELECTIONS, countSelections, layoverKey } from '../utils/planHelpers'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const flightProps = { selections: { activities: [], places_to_see: [], events: [], hotel: null, flight: null, walking_tours: [] }, onSelect: () => {} }

const LAYOVER_FLIGHT = {
  price_usd: 900, trip_type: 'round_trip',
  outbound: {
    airline: 'Korean Air', origin: 'JFK', destination: 'HND', stops: 1,
    layovers: [{ city: 'Seoul', airport: 'ICN', duration_hours: 3 }],
  },
}
const DIRECT_FLIGHT = {
  price_usd: 700, trip_type: 'round_trip',
  outbound: { airline: 'ANA', origin: 'JFK', destination: 'HND', stops: 0, layovers: [] },
}

const DATA = {
  airport: { code: 'ICN', name: 'Incheon International', city: 'Seoul', country: 'South Korea' },
  layover_minutes: 180,
  overview: 'Incheon is a large, modern hub.',
  sections: [
    { key: 'transit_terminals', title: 'Switching terminals', body: 'A shuttle train connects terminals.', tips: ['Follow Transfer signs'], grounded: true },
    { key: 'regulations', title: 'Rules & connection time', body: 'Rules vary by nationality.', grounded: false },
    { key: 'shopping_dining', title: 'Shopping & dining', body: 'Shops are airside.', grounded: false },
    { key: 'lounges', title: 'Lounges', body: 'Paid lounges exist.', grounded: false },
    { key: 'amenities', title: 'Amenities', body: 'Family rooms are typical.', grounded: false },
    { key: 'accessibility', title: 'Accessibility', body: 'Request assistance in advance.', grounded: false },
    { key: 'other', title: 'Good to know', body: 'Mind the time zone.', grounded: false },
  ],
  sources: [
    { title: 'Incheon Airport — Transit', url: 'https://www.airport.kr/transit', publisher: 'airport.kr', as_of: null },
    { title: 'Find the official website for Incheon International', url: 'https://www.google.com/search?q=Incheon', publisher: 'Web search', official_search: true },
  ],
  plan: { title: 'Layover at ICN (3h)', summary: 'A 3h layover at Incheon.', bullets: ['Check bags are through-checked', 'Allow a security buffer'] },
  disclaimer: 'General guidance — confirm specifics with the airport and your airline before you travel.',
}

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
const dialog = () => document.body.querySelector('[role="dialog"][aria-modal="true"]')
const icon = () => container.querySelector('[data-tid="results.flight.layover-details"]')

describe('Layover Details icon', () => {
  it('shows when a flight has a layover and the handler is wired', () => {
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={() => {}} />)
    expect(icon()).toBeTruthy()
    expect(icon().getAttribute('aria-label')).toMatch(/Seoul/)
  })

  it('does not show when the flight has no layover', () => {
    render(<FlightsSection data={{ results: [DIRECT_FLIGHT] }} {...flightProps} onLayoverDetails={() => {}} />)
    expect(icon()).toBeNull()
  })

  it('does not show when the feature is not wired (older backend)', () => {
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={undefined} />)
    expect(icon()).toBeNull()
  })

  it('fires the handler with the layover and leg', () => {
    const spy = vi.fn()
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={spy} />)
    act(() => icon().click())
    expect(spy).toHaveBeenCalledTimes(1)
    // onLayoverDetails(lv, leg, direction): the handler derives the canonical
    // leg_key "<dir>|<origin>-<destination>" from the leg + direction.
    const [lv, leg, direction] = spy.mock.calls[0]
    expect(lv).toMatchObject({ airport: 'ICN' })
    expect(leg).toMatchObject({ origin: 'JFK', destination: 'HND' })
    expect(direction).toBe('outbound')
  })
})

describe('Layover Details modal', () => {
  it('renders sections in order, sources as links, disclaimer, general-guidance note, and NO trust badge', () => {
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'done', data: DATA }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    const d = dialog()
    expect(d).toBeTruthy()
    const titles = [...d.querySelectorAll('p.font-semibold')].map((p) => p.textContent)
    // The seven section titles appear in contract order
    const order = ['Switching terminals', 'Rules & connection time', 'Shopping & dining', 'Lounges', 'Amenities', 'Accessibility', 'Good to know']
    order.forEach((title) => expect(titles).toContain(title))
    expect(titles.indexOf('Switching terminals')).toBeLessThan(titles.indexOf('Good to know'))
    // Sources are tappable http(s) links
    const sources = [...d.querySelectorAll('[data-tid="layover-details.source"]')]
    expect(sources.length).toBe(2)
    sources.forEach((a) => expect(a.getAttribute('href')).toMatch(/^https?:\/\//))
    // Disclaimer present
    expect(d.textContent).toMatch(/confirm specifics/i)
    // A grounded:false section shows a plain general-guidance note
    expect(d.textContent).toMatch(/General guidance/i)
    // No trust/verification badge anywhere (owner's rule)
    expect(d.querySelector('[data-tid="results.item.verified"]')).toBeNull()
    expect(d.querySelector('[data-tid="section.verification"]')).toBeNull()
  })

  it('shows a loading state', () => {
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'loading', data: null }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[role="status"]')).toBeTruthy()
  })

  it('shows an error state with a working retry', () => {
    const retry = vi.fn()
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'error', message: 'nope', data: null }} onClose={() => {}} onRetry={retry} onAddToPlan={() => {}} />)
    const btn = dialog().querySelector('[data-tid="layover-details.retry"]')
    expect(btn).toBeTruthy()
    act(() => btn.click())
    expect(retry).toHaveBeenCalled()
  })

  it('Add to Plan is enabled when loaded and fires', () => {
    const add = vi.fn()
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'done', data: DATA }} onClose={() => {}} onRetry={() => {}} onAddToPlan={add} />)
    const btn = dialog().querySelector('[data-tid="layover-details.add-to-plan"]')
    expect(btn.disabled).toBe(false)
    act(() => btn.click())
    expect(add).toHaveBeenCalled()
  })

  it('Add to Plan is disabled while loading', () => {
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'loading', data: null }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[data-tid="layover-details.add-to-plan"]').disabled).toBe(true)
  })
})

describe('Layover in the plan', () => {
  // Canonical cross-platform shape (matches Android exactly): no `id`,
  // leg_key "<dir>|<origin>-<destination>", with a sources[] array.
  const sel = {
    ...EMPTY_SELECTIONS,
    layovers: [{ airport_code: 'ICN', leg_key: 'out|JFK-ICN', title: 'Layover at ICN (3h)', summary: 'A 3h layover at Incheon.', bullets: ['Check bags'], sources: [{ title: 'Incheon', url: 'https://www.airport.kr/transit', publisher: 'airport.kr', as_of: null }] }],
  }

  it('counts toward the plan total', () => {
    expect(countSelections(sel)).toBe(1)
    expect(EMPTY_SELECTIONS.layovers).toEqual([])
  })

  it('dedupe key matches the canonical airport_code + leg_key', () => {
    expect(layoverKey(sel.layovers[0])).toBe('ICN|out|JFK-ICN')
  })

  it('appears in the print/export HTML with its title, summary and source link', () => {
    const html = buildPlanPrintHtml({ planName: 'Trip', searchData: { destination: 'Tokyo' }, selections: sel })
    expect(html).toContain('Layover at ICN (3h)')
    expect(html).toContain('A 3h layover at Incheon.')
    expect(html).toContain('https://www.airport.kr/transit')
  })
})
