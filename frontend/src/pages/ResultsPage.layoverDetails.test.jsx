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
import { layoverBucket, pickPrefetchedLayover, layoverPlanSelection } from '../utils/layover'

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
const detailsLink = () => container.querySelector('[data-tid="results.flight.layover-details-link"]')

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

  // Owner addition: a "View Layover Details" text label next to the icon that
  // opens the SAME modal via the SAME handler. Accessible + own data-tid.
  it('shows a "View Layover Details" label that is an accessible button', () => {
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={() => {}} />)
    const link = detailsLink()
    expect(link).toBeTruthy()
    expect(link.tagName).toBe('BUTTON')
    expect(link.textContent).toMatch(/View Layover Details/i)
    expect(link.getAttribute('aria-label')).toMatch(/Seoul/)
  })

  it('the label fires the same handler as the icon, with the same arguments', () => {
    const spy = vi.fn()
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={spy} />)
    act(() => detailsLink().click())
    expect(spy).toHaveBeenCalledTimes(1)
    const [lv, leg, direction] = spy.mock.calls[0]
    expect(lv).toMatchObject({ airport: 'ICN' })
    expect(leg).toMatchObject({ origin: 'JFK', destination: 'HND' })
    expect(direction).toBe('outbound')
  })

  it('does not show the label when the feature is not wired', () => {
    render(<FlightsSection data={{ results: [LAYOVER_FLIGHT] }} {...flightProps} onLayoverDetails={undefined} />)
    expect(detailsLink()).toBeNull()
  })
})

describe('Layover bucket + pre-fetch lookup (SLA < 2s, no network)', () => {
  it('picks the bucket from the layover duration (half-open boundaries)', () => {
    expect(layoverBucket(0)).toBe('short')
    expect(layoverBucket(2.9)).toBe('short')
    expect(layoverBucket(3)).toBe('medium')
    expect(layoverBucket(5.9)).toBe('medium')
    expect(layoverBucket(6)).toBe('long')
    expect(layoverBucket(11.9)).toBe('long')
    expect(layoverBucket(12)).toBe('extended')
    expect(layoverBucket(30)).toBe('extended')
    // Unknown/invalid duration falls back to the smallest (safest) plan
    expect(layoverBucket(undefined)).toBe('short')
    expect(layoverBucket(NaN)).toBe('short')
  })

  // The pre-fetch map streamed during the search. A hit means the modal reads
  // this already-loaded object and renders with NO network call.
  const PREFETCH = {
    ICN: { airport_code: 'ICN', city: 'Seoul', country: 'South Korea', buckets: { medium: { ...DATA, _bucket: 'medium' }, long: { ...DATA, _bucket: 'long' } } },
    FRA: { airport_code: 'FRA', city: 'Frankfurt', country: 'Germany', buckets: { short: { error: 'boom' } } },
  }

  it('returns the pre-fetched details for (airport, duration-bucket) — the instant path', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'ICN', 4)._bucket).toBe('medium')  // 4h -> medium
    expect(pickPrefetchedLayover(PREFETCH, 'ICN', 8)._bucket).toBe('long')    // 8h -> long
  })

  it('falls back (null) on a miss: unknown airport, missing bucket, or empty map', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'ICN', 2)).toBeNull()   // short not pre-fetched
    expect(pickPrefetchedLayover(PREFETCH, 'LHR', 4)).toBeNull()   // airport not pre-fetched
    expect(pickPrefetchedLayover(null, 'ICN', 4)).toBeNull()       // older saved results
  })

  it('treats a pre-fetched error entry as a miss (never shows a stale error)', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'FRA', 2)).toBeNull()
  })
})

describe('Layover Details modal — v2 mini-itinerary', () => {
  const V2 = {
    ...DATA,
    plan: {
      headline: 'Your 4-hour layover at Incheon',
      duration_bucket: 'medium',
      can_leave_airport: true,
      leave_airport_note: 'Transit visa-free up to 24h for most nationalities — confirm officially.',
      steps: [
        { title: 'Freshen up in a lounge', detail: 'Matcha Lounge is airside near gate 253.', tie: 'lounges' },
        { title: 'Grab Korean fried chicken', detail: 'Food court, Terminal 1 landside.', tie: 'shopping_dining' },
      ],
      personalized_for: ['food', 'architecture'],
      grounded: true,
    },
  }

  it('renders the headline, feasibility line and ordered steps, then the 7 sections, no badge', () => {
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'done', data: V2 }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    const d = dialog()
    const planBlock = d.querySelector('[data-tid="layover-details.plan"]')
    expect(planBlock).toBeTruthy()
    expect(planBlock.textContent).toMatch(/Your 4-hour layover at Incheon/)
    // Feasibility: can_leave_airport true -> "You can leave the airport" + note
    expect(planBlock.textContent).toMatch(/You can leave the airport/i)
    expect(planBlock.textContent).toMatch(/Transit visa-free up to 24h/)
    // Ordered steps
    const steps = [...planBlock.querySelectorAll('ol > li')]
    expect(steps.length).toBe(2)
    expect(steps[0].textContent).toMatch(/Freshen up in a lounge/)
    expect(steps[1].textContent).toMatch(/Korean fried chicken/)
    // The 7 grounded sections still render after the plan
    expect(d.textContent).toMatch(/Switching terminals/)
    expect(d.textContent).toMatch(/Good to know/)
    // No trust/verification badge (owner's rule)
    expect(d.querySelector('[data-tid="results.item.verified"]')).toBeNull()
    expect(d.querySelector('[data-tid="section.verification"]')).toBeNull()
  })

  it('shows "Transit rules unconfirmed" when can_leave_airport is null', () => {
    const info = { label: 'Seoul', status: 'done', data: { ...V2, plan: { ...V2.plan, can_leave_airport: null } } }
    render(<LayoverDetailsModal info={info} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[data-tid="layover-details.plan"]').textContent).toMatch(/Transit rules unconfirmed/i)
  })

  it('shows a general-guidance note when the plan is ungrounded', () => {
    const info = { label: 'Seoul', status: 'done', data: { ...V2, plan: { ...V2.plan, grounded: false } } }
    render(<LayoverDetailsModal info={info} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[data-tid="layover-details.plan"]').textContent).toMatch(/general plan shaped by your trip/i)
  })

  it('renders no v2 plan block for an older backend\'s v1 plan (headline/steps absent)', () => {
    // DATA.plan is the v1 shape {title, summary, bullets} — no v2 signals.
    render(<LayoverDetailsModal info={{ label: 'Seoul', status: 'done', data: DATA }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[data-tid="layover-details.plan"]')).toBeNull()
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

  // The stored entry is built ONLY from the v1 fields plan.title/summary/
  // bullets, which the backend ALWAYS populates (v2 plan is a superset). The v2
  // display fields (headline/steps) are NEVER stored. This keeps the stored
  // entry byte-identical to Android.
  const ctx = { airport: 'ICN', leg_key: 'out|JFK-ICN', label: 'Seoul' }

  it('reads the v1 fields (title/summary/bullets) from a v2 superset plan, ignoring headline/steps', () => {
    const data = {
      overview: 'Incheon is a large, modern hub.',
      plan: {
        // v2 display fields — must NOT reach the stored entry
        headline: 'Your 4-hour layover at Incheon',
        steps: [{ title: 'Freshen up in a lounge', detail: 'Matcha Lounge, airside' }],
        can_leave_airport: true,
        // v1 fields the backend always populates — the ONLY source of the entry
        title: 'Layover at ICN (4h)',
        summary: 'A 4h layover at Incheon.',
        bullets: ['Check bags are through-checked', 'Allow a security buffer'],
      },
      sources: [{ title: 'Incheon — Transit', url: 'https://www.airport.kr/transit', publisher: 'airport.kr', as_of: null }],
    }
    const entry = layoverPlanSelection(ctx, data)
    expect(entry).toEqual({
      airport_code: 'ICN',
      leg_key: 'out|JFK-ICN',
      title: 'Layover at ICN (4h)',
      summary: 'A 4h layover at Incheon.',
      bullets: ['Check bags are through-checked', 'Allow a security buffer'],
      sources: [{ title: 'Incheon — Transit', url: 'https://www.airport.kr/transit', publisher: 'airport.kr', as_of: null }],
    })
    // Dedupe key is still airport_code + leg_key
    expect(layoverKey(entry)).toBe('ICN|out|JFK-ICN')
  })

  it('reads the same v1 fields from an older v1 backend', () => {
    const data = { plan: { title: 'Layover at ICN (3h)', summary: 'A 3h layover at Incheon.', bullets: ['Check bags'] }, sources: [] }
    const entry = layoverPlanSelection(ctx, data)
    expect(entry.title).toBe('Layover at ICN (3h)')
    expect(entry.summary).toBe('A 3h layover at Incheon.')
    expect(entry.bullets).toEqual(['Check bags'])
    expect(entry.sources).toEqual([])
  })

  it('falls back to the layover label / overview when the plan omits v1 fields', () => {
    const entry = layoverPlanSelection(ctx, { overview: 'A layover at Incheon.', plan: {}, sources: [] })
    expect(entry.title).toBe('Seoul')
    expect(entry.summary).toBe('A layover at Incheon.')
    expect(entry.bullets).toEqual([])
  })
})
