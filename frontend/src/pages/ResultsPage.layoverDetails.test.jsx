// @vitest-environment jsdom
// Layover Details v3.1: the info icon + "View Layover Details" label open the
// modal; the modal renders the transit block (still SOURCED), the personalized
// plan and each section as an EXPANDABLE list of airport-specific AI-knowledge
// items that carry NO source link (covered by the AI-generated disclaimer in
// the footer); empty sections are hidden; no trust badge and no "general
// guidance"/"general plan" copy; Add to Plan fires; the layovers selection
// round-trips into print/export.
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

// A v3.1 LayoverDetails payload: AI-knowledge items[] (NO source), a SOURCED
// transit block, a plan, a deliberately EMPTY section that must be hidden, and
// a response-level `sources` holding only the official-site search link.
const DATA = {
  airport: { code: 'CDG', name: 'Paris–Charles de Gaulle', city: 'Paris', country: 'France' },
  layover_minutes: 240,
  sections: [
    { key: 'terminal_transfer', title: 'Getting between terminals', items: [
      { name: 'CDGVAL shuttle', location: 'airside, all terminals', detail: 'Free automatic train', hours: '24h' },
    ] },
    { key: 'shopping_dining', title: 'Shopping & dining', items: [
      { name: 'Ladurée', location: 'Terminal 2E, Hall L', detail: 'Macaron patisserie', hours: '06:00–21:30', cost: '€€' },
    ] },
    { key: 'lounges', title: 'Lounges', items: [
      { name: 'Air France Lounge', location: 'Terminal 2E', detail: 'Priority Pass accepted' },
    ] },
  ],
  transit: {
    nationality: 'American',
    can_leave_airport: true,
    rules: [
      { text: 'Visa-free airside transit; Schengen entry visa-free up to 90 days', source: 0 },
      { text: 'Cross-check: visa-free', source: 1 },
    ],
    sources: [
      { title: 'Official entry rules', url: 'https://official.example/entry', publisher: 'Immigration', as_of: '2026-01-01', official: true },
      { title: 'Wikipedia cross-check', url: 'https://en.wikipedia.org/wiki/visa', publisher: 'wikipedia.org', official: false },
    ],
  },
  plan: {
    title: 'Layover at CDG (4h)', summary: 'A 4h layover at Paris.',
    bullets: ['Check bags are through-checked', 'Allow a security buffer'],
    headline: 'Your 4-hour layover at Paris',
    duration_bucket: 'medium', personalized_for: ['food'],
    steps: [
      { title: 'Freshen up in a lounge', detail: 'Air France Lounge, Terminal 2E.', tie: 'lounges' },
      { title: 'Grab macarons airside', detail: 'Ladurée, Hall L.', tie: 'shopping_dining' },
    ],
  },
  sources: [
    { title: 'Find the official website for Paris–Charles de Gaulle', url: 'https://www.google.com/search?q=cdg', publisher: 'Web search', official_search: true },
  ],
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

describe('Layover Details icon + label', () => {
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
    const [lv, leg, direction] = spy.mock.calls[0]
    expect(lv).toMatchObject({ airport: 'ICN' })
    expect(leg).toMatchObject({ origin: 'JFK', destination: 'HND' })
    expect(direction).toBe('outbound')
  })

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

// "Make the most of it" (the Layover Optimizer, data-tid="results.flight.layover")
// is for LONG layovers only: it shows when the layover is >= 5h (LONG_LAYOVER_HOURS)
// and is hidden below that, so short layovers lean on "View Layover Details" alone.
// This locks the threshold on web; Android mirrors it in LayoverMakeMostTest.kt.
describe('"Make the most of it" — long-layover gating (>= 5h)', () => {
  const makeMost = () => container.querySelector('[data-tid="results.flight.layover"]')
  const flightWithLayoverHours = (hours) => ({
    price_usd: 900,
    trip_type: 'round_trip',
    outbound: {
      airline: 'Korean Air', origin: 'JFK', destination: 'HND', stops: 1,
      layovers: [{ city: 'Seoul', airport: 'ICN', ...(hours == null ? {} : { duration_hours: hours }) }],
    },
  })

  it('is hidden for a short (<5h) layover even when the handler is wired', () => {
    render(<FlightsSection data={{ results: [flightWithLayoverHours(3)] }} {...flightProps} onLayover={() => {}} onLayoverDetails={() => {}} />)
    expect(makeMost()).toBeNull()
  })

  it('is hidden just below the 5h threshold (4.9h)', () => {
    render(<FlightsSection data={{ results: [flightWithLayoverHours(4.9)] }} {...flightProps} onLayover={() => {}} />)
    expect(makeMost()).toBeNull()
  })

  it('is hidden when the layover duration is unknown', () => {
    render(<FlightsSection data={{ results: [flightWithLayoverHours(null)] }} {...flightProps} onLayover={() => {}} />)
    expect(makeMost()).toBeNull()
  })

  it('shows at exactly the 5h threshold when the handler is wired', () => {
    render(<FlightsSection data={{ results: [flightWithLayoverHours(5)] }} {...flightProps} onLayover={() => {}} />)
    const btn = makeMost()
    expect(btn).toBeTruthy()
    expect(btn.textContent).toMatch(/Make the most of it/i)
  })

  it('shows for a long (>5h) layover and fires the handler with that layover', () => {
    const spy = vi.fn()
    render(<FlightsSection data={{ results: [flightWithLayoverHours(6)] }} {...flightProps} onLayover={spy} />)
    const btn = makeMost()
    expect(btn).toBeTruthy()
    act(() => btn.click())
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][0]).toMatchObject({ airport: 'ICN', duration_hours: 6 })
  })

  it('is hidden when the optimizer handler is not wired, regardless of duration', () => {
    render(<FlightsSection data={{ results: [flightWithLayoverHours(6)] }} {...flightProps} onLayover={undefined} />)
    expect(makeMost()).toBeNull()
  })

  it('does not show on a direct flight (no layover)', () => {
    render(<FlightsSection data={{ results: [DIRECT_FLIGHT] }} {...flightProps} onLayover={() => {}} />)
    expect(makeMost()).toBeNull()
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
    expect(layoverBucket(undefined)).toBe('short')
    expect(layoverBucket(NaN)).toBe('short')
  })

  const PREFETCH = {
    CDG: { airport_code: 'CDG', city: 'Paris', country: 'France', buckets: { medium: { ...DATA, _bucket: 'medium' }, long: { ...DATA, _bucket: 'long' } } },
    FRA: { airport_code: 'FRA', city: 'Frankfurt', country: 'Germany', buckets: { short: { error: 'boom' } } },
  }

  it('returns the pre-fetched details for (airport, duration-bucket) — the instant path', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'CDG', 4)._bucket).toBe('medium')
    expect(pickPrefetchedLayover(PREFETCH, 'CDG', 8)._bucket).toBe('long')
  })

  it('falls back (null) on a miss: unknown airport, missing bucket, or empty map', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'CDG', 2)).toBeNull()
    expect(pickPrefetchedLayover(PREFETCH, 'LHR', 4)).toBeNull()
    expect(pickPrefetchedLayover(null, 'CDG', 4)).toBeNull()
  })

  it('treats a pre-fetched error entry as a miss (never shows a stale error)', () => {
    expect(pickPrefetchedLayover(PREFETCH, 'FRA', 2)).toBeNull()
  })
})

describe('Layover Details modal — v3', () => {
  const open = (data = DATA) =>
    render(<LayoverDetailsModal info={{ label: 'Paris', status: 'done', data }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)

  it('renders the personalized plan: headline + ordered steps', () => {
    open()
    const plan = dialog().querySelector('[data-tid="layover-details.plan"]')
    expect(plan).toBeTruthy()
    expect(plan.textContent).toMatch(/Your 4-hour layover at Paris/)
    const steps = [...plan.querySelectorAll('ol > li')]
    expect(steps.length).toBe(2)
    expect(steps[0].textContent).toMatch(/Freshen up in a lounge/)
    expect(steps[1].textContent).toMatch(/macarons/i)
  })

  it('renders the transit block: feasibility, nationality, rules with sources + an Official marker', () => {
    open()
    const transit = dialog().querySelector('[data-tid="layover-details.transit"]')
    expect(transit).toBeTruthy()
    expect(transit.textContent).toMatch(/Transit & entry rules/i)
    expect(transit.textContent).toMatch(/You can leave the airport/i)
    expect(transit.textContent).toMatch(/American/)
    expect(transit.textContent).toMatch(/Visa-free airside transit/)
    // per-rule source links, and a textual "Official" marker (not a badge)
    const srcLinks = [...transit.querySelectorAll('[data-tid="layover-details.transit-source"]')]
    expect(srcLinks.length).toBeGreaterThanOrEqual(1)
    srcLinks.forEach((a) => expect(a.getAttribute('href')).toMatch(/^https?:\/\//))
    expect(transit.textContent).toMatch(/Official/)
  })

  it('renders each non-empty section as an expandable list of AI items WITHOUT a source link', () => {
    open()
    const d = dialog()
    const sections = [...d.querySelectorAll('[data-tid="layover-details.section"]')]
    // terminal_transfer, shopping_dining, lounges — all non-empty
    expect(sections.length).toBe(3)
    expect(d.textContent).toMatch(/Getting between terminals/)
    expect(d.textContent).toMatch(/Ladurée/)
    // item carries hours/cost when present…
    expect(d.textContent).toMatch(/06:00–21:30/)
    expect(d.textContent).toMatch(/€€/)
    // …but AI-knowledge items carry NO per-item source link (v3.1, disclaimer-covered)
    const itemSources = [...d.querySelectorAll('[data-tid="layover-details.item-source"]')]
    expect(itemSources.length).toBe(0)
  })

  it('shows the AI-generated disclaimer in the footer, covering the non-transit content', () => {
    open()
    const note = dialog().querySelector('[data-tid="layover-details.ai-disclaimer"]')
    expect(note).toBeTruthy()
    expect(note.textContent).toMatch(/AI-generated/i)
    // and it distinguishes the sourced transit/entry layer
    expect(note.textContent).toMatch(/official sources/i)
  })

  it('still renders the transit block with real per-rule SOURCE links + Official marker', () => {
    open()
    const transit = dialog().querySelector('[data-tid="layover-details.transit"]')
    const srcLinks = [...transit.querySelectorAll('[data-tid="layover-details.transit-source"]')]
    expect(srcLinks.length).toBeGreaterThanOrEqual(1)
    srcLinks.forEach((a) => expect(a.getAttribute('href')).toMatch(/^https?:\/\//))
    expect(transit.textContent).toMatch(/Official/)
  })

  it('a section toggle collapses and expands its items', () => {
    open()
    const section = dialog().querySelector('[data-tid="layover-details.section"]')
    const toggle = section.querySelector('[data-tid="layover-details.section-toggle"]')
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(section.querySelector('[data-tid="layover-details.item"]')).toBeTruthy()
    act(() => toggle.click())
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(section.querySelector('[data-tid="layover-details.item"]')).toBeNull()
  })

  it('hides empty sections (no items)', () => {
    const data = { ...DATA, sections: [...DATA.sections, { key: 'amenities', title: 'Amenities', items: [] }] }
    open(data)
    // still exactly 3 rendered sections — the empty "Amenities" is hidden
    expect([...dialog().querySelectorAll('[data-tid="layover-details.section"]')].length).toBe(3)
    expect(dialog().textContent).not.toMatch(/Amenities/)
  })

  it('renders the consolidated sources list with ONLY the official-site search link (no AI item sources)', () => {
    open()
    const sources = [...dialog().querySelectorAll('[data-tid="layover-details.source"]')]
    expect(sources.length).toBe(1)
    sources.forEach((a) => expect(a.getAttribute('href')).toMatch(/^https?:\/\//))
    expect(dialog().textContent).toMatch(/Find the official website/)
  })

  it('shows NO trust/verification badge and NO "general guidance"/"general plan" copy', () => {
    open()
    const d = dialog()
    expect(d.querySelector('[data-tid="results.item.verified"]')).toBeNull()
    expect(d.querySelector('[data-tid="section.verification"]')).toBeNull()
    expect(d.textContent.toLowerCase()).not.toMatch(/general guidance/)
    expect(d.textContent.toLowerCase()).not.toMatch(/general plan/)
  })

  it('renders no plan block for a v1-only plan (no headline/steps)', () => {
    const data = { ...DATA, plan: { title: 'Layover at CDG (4h)', summary: 's', bullets: ['b'] } }
    open(data)
    expect(dialog().querySelector('[data-tid="layover-details.plan"]')).toBeNull()
  })

  it('renders no transit block when there are no rules', () => {
    const data = { ...DATA, transit: { nationality: 'American', rules: [], sources: [] } }
    open(data)
    expect(dialog().querySelector('[data-tid="layover-details.transit"]')).toBeNull()
  })

  it('shows a loading state', () => {
    render(<LayoverDetailsModal info={{ label: 'Paris', status: 'loading', data: null }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[role="status"]')).toBeTruthy()
  })

  it('shows an error state with a working retry', () => {
    const retry = vi.fn()
    render(<LayoverDetailsModal info={{ label: 'Paris', status: 'error', message: 'nope', data: null }} onClose={() => {}} onRetry={retry} onAddToPlan={() => {}} />)
    const btn = dialog().querySelector('[data-tid="layover-details.retry"]')
    expect(btn).toBeTruthy()
    act(() => btn.click())
    expect(retry).toHaveBeenCalled()
  })

  it('Add to Plan is enabled when loaded and fires', () => {
    const add = vi.fn()
    render(<LayoverDetailsModal info={{ label: 'Paris', status: 'done', data: DATA }} onClose={() => {}} onRetry={() => {}} onAddToPlan={add} />)
    const btn = dialog().querySelector('[data-tid="layover-details.add-to-plan"]')
    expect(btn.disabled).toBe(false)
    act(() => btn.click())
    expect(add).toHaveBeenCalled()
  })

  it('Add to Plan is disabled while loading', () => {
    render(<LayoverDetailsModal info={{ label: 'Paris', status: 'loading', data: null }} onClose={() => {}} onRetry={() => {}} onAddToPlan={() => {}} />)
    expect(dialog().querySelector('[data-tid="layover-details.add-to-plan"]').disabled).toBe(true)
  })
})

describe('Layover in the plan (stored entry byte-identical)', () => {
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

  const ctx = { airport: 'ICN', leg_key: 'out|JFK-ICN', label: 'Seoul' }

  it('reads the v1 fields (title/summary/bullets) from a v3 superset plan, ignoring headline/steps', () => {
    const data = {
      plan: {
        headline: 'Your 4-hour layover at Incheon',
        steps: [{ title: 'Freshen up in a lounge', detail: 'Matcha Lounge, airside' }],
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

  it('falls back to the layover label when the plan omits v1 fields', () => {
    const entry = layoverPlanSelection(ctx, { plan: {}, sources: [] })
    expect(entry.title).toBe('Seoul')
    expect(entry.bullets).toEqual([])
  })
})
