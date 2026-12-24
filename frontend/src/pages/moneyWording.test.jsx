// @vitest-environment jsdom
// Open decision 12 (docs/Verification-Architecture.md): money wording that
// claimed more than the app knows. Each test is a case where the old wording
// would have been false.
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { PricingAdvisorBanner } from './ResultsPage'
import { DestinationCard } from './SearchPage'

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
    // An unknown status is worded as the neutral one, never left blank or raw
    render(<PricingAdvisorBanner data={advisor({ price_status: 'weird' })} departureDate="2099-01-01" />)
    expect(text()).toContain('AI estimate: about the usual level')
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
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 4 })} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]').textContent)
      .toBe('Whole trip for all 4 travellers together, flights included.')
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: 1 })} onSelect={() => {}} />)
    expect(text()).toContain('Whole trip for 1 traveller, flights included.')
  })

  it('claims nothing about the party with an older backend or a junk value', () => {
    render(<DestinationCard dest={dest()} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
    render(<DestinationCard dest={dest({ cost_covers: 'party', cost_travelers: '4' })} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
    render(<DestinationCard dest={dest({ cost_covers: 'person', cost_travelers: 4 })} onSelect={() => {}} />)
    expect(container.querySelector('[data-testid="discover-cost-covers"]')).toBeNull()
  })
})
