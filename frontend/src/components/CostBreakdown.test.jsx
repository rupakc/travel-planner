// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import CostBreakdown from './CostBreakdown'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const TRIP = { departure_date: '2027-04-01', return_date: '2027-04-07', num_travelers: 2, budget_usd: 3000 }
const LIVE = { price_usd: 1640, live_fare: true }
const HOTEL = { name: 'Hotel Asakusa', price_per_night_usd: 140 }

describe('CostBreakdown', () => {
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
  const render = (selections, searchData = TRIP) => act(() => root.render(<CostBreakdown selections={selections} searchData={searchData} />))
  const text = () => container.textContent

  it('prices everything for the whole party and says how', () => {
    render({ flight: LIVE, hotel: HOTEL, activities: [{ name: 'Sumo morning', price_usd: 95 }] })
    expect(text()).toContain('$1,640')
    expect(text()).toContain('live fare, already for all travellers')
    expect(text()).toContain('$840')
    expect(text()).toContain('nightly rate × nights (6) × rooms (1)')
    expect(text()).toContain('$190')
    expect(text()).toContain('price per person × 2')
    expect(text()).toContain('Total for all 2 travellers.')
    expect(text()).toContain('$1,335 per person')
    expect(text()).toContain('We assumed 1 room: one for every two travellers.')
    // a live fare is among them, so not "these prices" but "some of these prices"
    expect(text()).toContain('Some of these prices were written by AI and are not live prices.')
    expect(text()).not.toContain('By estimates: these prices')
    expect(text()).toContain('Meals and local transport are not included.')
    expect(container.querySelector('[data-testid="cost-notes"]').getAttribute('role')).toBe('status')
  })

  it('lists an item without a price and never shows it as $0', () => {
    render({ flight: LIVE, activities: [{ name: 'Tea ceremony' }] })
    expect(container.querySelector('[data-testid="cost-unknown"]').textContent)
      .toBe('1 item has no price and is not counted: Tea ceremony.')
    expect(text()).not.toContain('$0')
    // a live fare alone is not an estimate
    expect(text()).not.toContain('By estimates')
  })

  it('still speaks when nothing has a price', () => {
    render({ hotel: { name: 'Lumen', price_per_night_usd: 100 } }, { num_travelers: 2 })
    expect(text()).toContain('1 item has no price and is not counted: Lumen.')
    expect(container.querySelector('[role="img"]')).toBeNull()
  })

  it('renders nothing for an empty plan, and adds no badge of any kind', () => {
    render({})
    expect(container.innerHTML).toBe('')
    render({ flight: LIVE })
    expect(container.querySelector('[class*="rounded-full"][class*="border"]')).toBeNull()
  })

  it('says "these prices" only when every price is AI-written, and names each unpriced item once', () => {
    render({ flight: { price_usd: 500 }, flights: [{ price_usd: null }, { price_usd: null }], hotel: {} })
    expect(text()).toContain('By estimates: these prices were written by AI and are not live prices.')
    expect(container.querySelector('[data-testid="cost-unknown"]').textContent)
      .toBe('3 items have no price and are not counted: Flights, Hotel.')
  })

  it('names the assumptions it made about children', () => {
    render({ flight: { price_usd: 500 } }, { ...TRIP, children: 1 })
    expect(text()).toContain('Children are counted at the full price.')
  })
})
