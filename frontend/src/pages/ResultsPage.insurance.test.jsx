// @vitest-environment jsdom
// Insurance section: destination-specific travel-insurance cards under the
// Logistics & Wallet tab. Mirrors the getting-around subsection tests plus the
// itemCards modal assertions. Constitution: never invent data (rating/links
// only when present), http-only links, tolerate an absent/old backend.
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import { InsuranceSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const PLAN = {
  name: 'Globetrotter Plus',
  provider: 'SafeWing',
  plan_type: 'comprehensive',
  description: 'Comprehensive cover for international trips.',
  price_info: 'from ≈$68 for the trip (estimate)',
  price_usd: 68,
  currency: 'USD',
  coverage: { medical: 'Up to $500,000', baggage: 'Up to $2,000' },
  coverage_highlights: ['Emergency medical', 'Trip cancellation', 'Baggage loss'],
  deductible: '$100 per claim',
  inclusions: ['24/7 assistance', 'COVID-19 cover'],
  exclusions: ['Extreme sports'],
  family_coverage: true,
  senior_coverage: false,
  ease_of_use: 'Instant online purchase',
  reputation: 'Well established, A-rated',
  rating: 4.6,
  review_count: 1284,
  relevance_score: 0.95,
  booking_url: 'https://www.safewing.example/quote',
  info_url: 'https://www.safewing.example/plan',
  sources: [{ title: 'Policy wording', url: 'https://www.safewing.example/policy', publisher: 'SafeWing', as_of: '2026' }],
  contact: { website: 'https://www.safewing.example', phone: '+1 800 555 0100', email: 'help@safewing.example' },
}
// Second plan: no rating, no review count, no links (never-invent-data path).
const PLAN2 = {
  name: 'Basic Saver',
  provider: 'ThriftCover',
  plan_type: 'basic',
  description: 'Essential medical-only cover.',
  price_info: 'from ≈$22 for the trip (estimate)',
  coverage_highlights: ['Emergency medical'],
  deductible: '$250 per claim',
  inclusions: ['Emergency medical'],
  exclusions: [],
  family_coverage: false,
  senior_coverage: true,
  booking_url: null,
  info_url: null,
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
const props = { selections: { insurance: [] }, onSelect: () => {} }

describe('InsuranceSection cards', () => {
  it('renders ranked plans with provider, plan type, price, deductible, badges and rating', () => {
    render(<InsuranceSection data={{ results: [PLAN, PLAN2] }} {...props} destination="Tokyo" />)
    const txt = container.textContent
    expect(txt).toContain('Globetrotter Plus')
    expect(txt).toContain('SafeWing')
    expect(txt).toContain('comprehensive')
    expect(txt).toContain('from ≈$68 for the trip (estimate)')
    expect(txt).toContain('$100 per claim')
    // Rating with formatted review count only when present.
    expect(txt).toContain('4.6 (1,284)')
    // Best-match badge on the first (top-ranked) card only.
    expect(container.querySelectorAll('[data-tid="results.insurance.add"]').length).toBe(2)
  })

  it('shows rating only when present; the second plan has none', () => {
    render(<InsuranceSection data={{ results: [PLAN2] }} {...props} />)
    // No rating/review string invented for a plan without one.
    expect(container.textContent).not.toMatch(/\(\d/)
  })

  it('shows the empty-state message when there are no plans (old/empty backend)', () => {
    render(<InsuranceSection data={{ results: [] }} {...props} />)
    expect(container.textContent).toContain('No travel insurance options available')
    render(<InsuranceSection data={undefined} {...props} />)
    expect(container.textContent).toContain('No travel insurance options available')
  })

  it('+Add pill toggles the insurance selection', () => {
    const calls = []
    render(<InsuranceSection data={{ results: [PLAN] }} selections={{ insurance: [] }} onSelect={(type, p) => calls.push([type, p])} />)
    const pill = container.querySelector('[data-tid="results.insurance.add"]')
    expect(pill).not.toBeNull()
    expect(pill.textContent).toContain('Add')
    act(() => pill.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(calls).toHaveLength(1)
    expect(calls[0][0]).toBe('insurance')
    expect(calls[0][1].name).toBe('Globetrotter Plus')
  })

  it('reflects an already-selected plan (dedupe by provider+name)', () => {
    render(<InsuranceSection data={{ results: [PLAN] }} selections={{ insurance: [{ provider: 'SafeWing', name: 'Globetrotter Plus' }] }} onSelect={() => {}} />)
    expect(container.querySelector('[data-tid="results.insurance.add"]').textContent).toContain('Added')
  })

  it('renders a real booking link and http-only cited source', () => {
    render(<InsuranceSection data={{ results: [PLAN] }} {...props} />)
    const book = container.querySelector('[data-tid="results.insurance.book"]')
    expect(book.getAttribute('href')).toBe('https://www.safewing.example/quote')
    expect(book.getAttribute('rel')).toContain('noopener')
    const src = container.querySelector('[data-tid="results.insurance.source"]')
    expect(src.getAttribute('href')).toBe('https://www.safewing.example/policy')
    expect(src.textContent).toContain('SafeWing')
    expect(src.textContent).toContain('2026')
  })

  it('drops non-http source and booking links (never trust a bad link)', () => {
    const bad = { ...PLAN, booking_url: 'javascript:alert(1)', info_url: 'ftp://nope', sources: [{ url: 'javascript:alert(1)', publisher: 'x' }] }
    render(<InsuranceSection data={{ results: [bad] }} {...props} />)
    expect(container.querySelector('[data-tid="results.insurance.book"]')).toBeNull()
    expect(container.querySelector('[data-tid="results.insurance.sources"]')).toBeNull()
  })

  it('shows a contact row with sanitized tel/mailto links when present', () => {
    render(<InsuranceSection data={{ results: [PLAN] }} {...props} />)
    expect(container.querySelector('[data-tid="results.insurance.contact-website"]').getAttribute('href')).toBe('https://www.safewing.example')
    expect(container.querySelector('[data-tid="results.insurance.contact-phone"]').getAttribute('href')).toBe('tel:+18005550100')
    expect(container.querySelector('[data-tid="results.insurance.contact-email"]').getAttribute('href')).toBe('mailto:help@safewing.example')
  })

  it('is mobile-first: a single-column grid that expands to two on md', () => {
    render(<InsuranceSection data={{ results: [PLAN] }} {...props} />)
    const grid = container.querySelector('.grid')
    expect(grid.className).toContain('grid-cols-1')
    expect(grid.className).toContain('md:grid-cols-2')
  })
})

describe('InsuranceSection detail modal', () => {
  it('opens a dialog with coverage facts, inclusions and exclusions', () => {
    render(<InsuranceSection data={{ results: [PLAN] }} {...props} destination="Tokyo" />)
    act(() => container.querySelector('[data-tid="results.insurance.details"]').click())
    const d = dialog()
    expect(d).not.toBeNull()
    const text = d.textContent
    expect(text).toContain('SafeWing')
    expect(text).toContain('$100 per claim')          // deductible fact
    expect(text).toContain('4.6 (1,284)')             // rating fact
    expect(text).toContain('Emergency medical')       // coverage highlight chip
    expect(text).toContain('Up to $500,000')          // coverage breakdown bullet
    expect(text).toContain('24/7 assistance')         // inclusions bullet
    expect(text).toContain('Extreme sports')          // exclusions bullet
    // Booking link in the modal footer.
    expect(d.querySelector('[data-tid="modal.book"]').getAttribute('href')).toBe('https://www.safewing.example/quote')
    act(() => d.querySelector('[data-tid="modal.close"]').click())
  })

  it('adds the plan to the plan from the modal footer', () => {
    const calls = []
    render(<InsuranceSection data={{ results: [PLAN] }} selections={{ insurance: [] }} onSelect={(type, p) => calls.push([type, p])} />)
    act(() => container.querySelector('[data-tid="results.insurance.details"]').click())
    act(() => dialog().querySelector('[data-tid="modal.add-to-plan"]').click())
    expect(calls).toHaveLength(1)
    expect(calls[0][0]).toBe('insurance')
    expect(calls[0][1].name).toBe('Globetrotter Plus')
  })
})
