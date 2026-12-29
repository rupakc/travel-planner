// @vitest-environment jsdom
// Open decision 12 (docs/Verification-Architecture.md): money wording that
// claimed more than the app knows. Each test is a case where the old wording
// would have been false.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { PricingAdvisorBanner } from './ResultsPage'
import { DestinationCard } from './SearchPage'
import { chatCostLabelKey } from './ChatPage'

vi.mock('../utils/analytics', () => ({ track: vi.fn() }))

globalThis.IS_REACT_ACT_ENVIRONMENT = true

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
const text = () => container.textContent

describe('pricing advisor: an AI sketch, never price history', () => {
  const advisor = (over = {}) => ({
    route: 'NYC → Tokyo',
    price_status: 'above_average',
    // What an older backend's model wrote: a measured-looking figure nobody measured
    price_status_label: '~15% above 90-day historical average for this route',
    recommendation: 'wait',
    recommendation_detail: 'Fares often dip 45–60 days ahead.',
    optimal_booking_window: '45–60 days before departure',
    trend_data: [{ days_before: 90, relative_price: 0.95 }, { days_before: 30, relative_price: 0.9 }, { days_before: 0, relative_price: 1.5 }],
    confidence: 'medium',
    disclaimer: 'Actual prices vary by airline, season, events, and real-time demand.',
    ...over,
  })

  it('words the status itself and never shows the model\'s "historical average" label', () => {
    render(<PricingAdvisorBanner data={advisor()} departureDate="2099-01-01" />)
    expect(text()).toContain('AI estimate: above the usual level')
    expect(text()).not.toContain('15%')
    expect(text()).not.toContain('historical average')
    render(<PricingAdvisorBanner data={advisor({ price_status: 'below_average' })} departureDate="2099-01-01" />)
    expect(text()).toContain('AI estimate: below the usual level')
    render(<PricingAdvisorBanner data={advisor({ price_status: 'average' })} departureDate="2099-01-01" />)
    expect(text()).toContain('AI estimate: about the usual level')
  })

  it('states no price verdict that nobody made: no fare, or an unknown status, shows no status at all', () => {
    const status = () => container.querySelector('[data-testid="pricing-status"]')
    // no fare was judged (the server sends null), a missing field, a value we do not know
    for (const price_status of [null, undefined, 'weird', '']) {
      render(<PricingAdvisorBanner data={advisor({ price_status })} departureDate="2099-01-01" />)
      expect(status()).toBeNull()
      expect(text()).not.toContain('the usual level')
      // the rest of the banner is still there
      expect(text()).toContain('AI tip: consider waiting')
    }
    render(<PricingAdvisorBanner data={advisor()} departureDate="2099-01-01" />)
    expect(status()).not.toBeNull()
  })

  it('gives a tip only for the two recommendations it knows', () => {
    // any value but "book_now" used to read "Consider waiting"
    for (const recommendation of [null, undefined, 'hold', '']) {
      render(<PricingAdvisorBanner data={advisor({ recommendation })} departureDate="2099-01-01" />)
      expect(text()).not.toContain('AI tip')
      expect(text()).toContain('AI estimate: above the usual level')
    }
    render(<PricingAdvisorBanner data={advisor({ recommendation: 'wait' })} departureDate="2099-01-01" />)
    expect(text()).toContain('AI tip: consider waiting')
  })

  it('shows the app\'s own footer only, never the model\'s free-text disclaimer', () => {
    // a result made before the deploy still carries the old disclaimer
    const old = 'Based on historical pricing patterns from training data. Actual prices vary by airline, season, events, and real-time demand.'
    render(<PricingAdvisorBanner data={advisor({ disclaimer: old })} departureDate="2099-01-01" />)
    expect(text()).not.toContain('historical pricing patterns')
    expect(text()).not.toContain('Actual prices vary')
    expect(text()).toContain("It is not this route's price history and not a live price.")
  })

  it('captions the chart as a sketch, not this route\'s price history', () => {
    render(<PricingAdvisorBanner data={advisor()} departureDate="2099-01-01" />)
    expect(container.querySelector('[data-testid="pricing-chart-caption"]').textContent)
      .toBe("AI sketch of how fares usually move before departure. Not this route's price history.")
    const svg = container.querySelector('svg[role="img"]')
    expect(svg.getAttribute('aria-label')).toContain('Not measured prices')
    // The footer no longer calls it a "historical pattern"
    expect(text()).not.toContain('Historical pattern')
    expect(text()).toContain("It is not this route's price history and not a live price.")
  })

  it('labels the tip and the confidence as the AI\'s own', () => {
    render(<PricingAdvisorBanner data={advisor()} departureDate="2099-01-01" />)
    expect(text()).toContain('AI tip: consider waiting')
    expect(text()).toContain("AI's own confidence:")
    render(<PricingAdvisorBanner data={advisor({ recommendation: 'book_now' })} departureDate="2099-01-01" />)
    expect(text()).toContain('AI tip: book now')
  })
})

describe('Surprise me card: the cost range says what it is and what it covers', () => {
  const dest = (over = {}) => ({ city: 'Lisbon', country: 'Portugal', estimated_cost_usd_low: 2800, estimated_cost_usd_high: 4400, visa_type: 'visa-free', visa_verified: true, ...over })

  it('calls the range an AI estimate, not a quote', () => {
    render(<DestinationCard dest={dest()} onSelect={() => {}} />)
    expect(text()).toContain('AI estimate, not a quote')
    expect(text()).not.toContain('rough estimate')
  })

  it('says it is for the whole party, flights included, when the backend says so', () => {
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 4 })} travellers={4} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]').textContent)
      .toBe('Whole trip for all 4 travellers together, flights included.')
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 1 })} travellers={1} onSelect={() => {}} />)
    expect(text()).toContain('Whole trip for 1 traveller, flights included.')
  })

  it('never states a party the traveller did not enter', () => {
    const covers = () => container.querySelector('[data-testid="discover-cost-covers"]')
    // the server answered for 3, the form sent 2 (or the card does not know): no sentence
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 3 })} travellers={2} onSelect={() => {}} />)
    expect(covers()).toBeNull()
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 3 })} onSelect={() => {}} />)
    expect(covers()).toBeNull()
  })

  it('claims nothing about the party with an older backend or a junk value', () => {
    render(<DestinationCard dest={dest()} travellers={4} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: '4' })} travellers={4} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
    render(<DestinationCard dest={dest({ cost_covers: 'person', cost_travelers: 4 })} travellers={4} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
  })
})

describe('chat plan total: what it covers is said only for a stamped plan', () => {
  it('uses the long sentence only with the server\'s stamp', () => {
    expect(chatCostLabelKey({ total_cost_usd: 900, cost_covers: 'person_activities_meals' })).toBe('trip.estCovers')
    // restored from this browser, saved in a plan, or from an older server: we do not know what it covers
    expect(chatCostLabelKey({ total_cost_usd: 900 })).toBe('trip.estPerPerson')
    expect(chatCostLabelKey({ total_cost_usd: 900, cost_covers: 'party' })).toBe('trip.estPerPerson')
    expect(chatCostLabelKey(null)).toBe('trip.estPerPerson')
  })
})
