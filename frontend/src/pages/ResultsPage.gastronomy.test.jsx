// @vitest-environment jsdom
// Gastronomy (Discover tab): eatery cards with cuisine/dietary/calorie/carbon/
// price/rating pills, Add-to-Plan, the View-details modal with the Must-Try
// block, the conditional Michelin sub-block, street-food markets, must-try
// dishes and the food-delivery apps sub-block with external links.
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import { GastronomySection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const VER = {
  status: 'verified', passed: 2, total: 3,
  verifiers: [
    { id: 'link', label: 'Own website', status: 'pass', detail: 'HTTP 200', url: 'https://maisen.example/' },
    { id: 'web_search', label: 'Web search', status: 'pass', detail: 'Matches', url: 'https://other.example/' },
    { id: 'ai_crosscheck', label: 'AI cross-check', status: 'info', detail: 'Consistent', url: null },
  ],
}
const IMG = { url: 'https://upload.wikimedia.org/x.jpg', source: 'wikimedia', alt: 'Photo', attribution: 'Jane', license: 'CC BY-SA 4.0', page_url: 'https://commons.wikimedia.org/wiki/File:x.jpg' }

const EATERY = {
  name: 'Tonkatsu Maisen', kind: 'restaurant', cuisine: 'Japanese',
  description: 'Famed for crispy pork cutlets.', neighbourhood: 'Aoyama', city: 'Tokyo',
  dietary: ['Vegetarian options'], calorie_level: 'high', price_tier: '$$', price_note: 'Around ¥2000',
  rating: 4.6, review_count: 1200, must_try: ['Kurobuta katsu', 'Ebi fry'],
  michelin_stars: null, world_renowned: false, carbon_level: 'medium',
  highlights: ['Historic bathhouse building'], why_eat: 'A Tokyo institution.',
  about: 'Long about text about the restaurant.', opening_hours: '11am–10pm',
  info_url: 'https://maisen.example/', maps_url: 'https://www.google.com/maps/search/?api=1&query=Tonkatsu%20Maisen',
  reservation_url: 'https://www.google.com/search?q=Tonkatsu%20Maisen%20reservation',
  verification: VER, image: IMG,
}
const MICHELIN = {
  name: 'Sukiyabashi Jiro', kind: 'fine_dining', cuisine: 'Sushi', description: 'Legendary sushi counter.',
  city: 'Tokyo', dietary: ['Pescatarian'], calorie_level: 'medium', carbon_level: 'low', price_tier: '$$$$',
  must_try: ['Omakase'], michelin_stars: 3, world_renowned: true,
}
const MARKET = {
  name: 'Tsukiji Outer Market', description: 'Bustling food stalls.', location: 'Chuo', city: 'Tokyo',
  hours: '5am–2pm', specialties: ['Fresh sushi', 'Tamagoyaki'],
  info_url: 'https://tsukiji.example/', maps_url: 'https://www.google.com/maps/search/?api=1&query=Tsukiji',
}
const DISH = { name: 'Monjayaki', description: 'Savory pan-fried batter.', where_to_try: 'Tsukishima', dietary: ['Vegetarian'], calorie_level: 'medium', carbon_level: 'low', exotic: true }
const APP = { name: 'Uber Eats', description: 'Wide coverage in Tokyo.', coverage_note: 'Most wards', website_url: 'https://ubereats.example/', android_url: 'https://play.google.com/store/apps/details?id=ubereats', ios_url: 'https://apps.apple.com/app/ubereats', info_url: null }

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
const chips = () => [...container.querySelectorAll('[data-tid="results.item.verified"]')]
const base = (over = {}) => ({ selections: { gastronomy: [] }, onSelect: () => {}, destination: 'Tokyo', ...over })

describe('Gastronomy section', () => {
  it('renders an empty state when every list is empty', () => {
    render(<GastronomySection data={{ results: [], street_food_markets: [], must_try_dishes: [], delivery_apps: [] }} {...base()} />)
    expect(container.textContent).toContain('No dining recommendations yet.')
  })

  it('tolerates a missing/old-backend payload without crashing', () => {
    render(<GastronomySection data={undefined} {...base()} />)
    expect(container.textContent).toContain('No dining recommendations yet.')
  })

  it('renders an eatery card with cuisine / dietary / calorie / carbon / price / rating pills', () => {
    render(<GastronomySection data={{ results: [EATERY] }} {...base()} />)
    const text = container.textContent
    expect(text).toContain('Tonkatsu Maisen')
    expect(text).toContain('Japanese')            // cuisine
    expect(text).toContain('Vegetarian options')  // dietary
    expect(text).toContain('high')                // calorie level
    expect(text).toContain('medium')              // carbon level
    expect(text).toContain('$$')                  // price tier
    expect(text).toContain('4.6')                 // rating (enriched)
    expect(text).toContain('1,200')               // review count
  })

  it('shows a positive-only per-item chip for a verified eatery', () => {
    render(<GastronomySection data={{ results: [EATERY] }} {...base()} />)
    expect(chips()).toHaveLength(1)
    expect(chips()[0].getAttribute('data-status')).toBe('verified')
  })

  it('+Add calls onSelect with the gastronomy item and shows the Added state when selected', () => {
    const calls = []
    render(<GastronomySection data={{ results: [EATERY] }} {...base({ onSelect: (t, v) => calls.push([t, v]) })} />)
    act(() => container.querySelector('[data-tid="results.gastronomy.add"]').click())
    expect(calls).toHaveLength(1)
    expect(calls[0][0]).toBe('gastronomy')
    expect(calls[0][1].name).toBe('Tonkatsu Maisen')
    render(<GastronomySection data={{ results: [EATERY] }} {...base({ selections: { gastronomy: [EATERY] } })} />)
    expect(container.querySelector('[data-tid="results.gastronomy.add"]').textContent).toContain('Added')
  })

  it('View details opens a modal with the Must-Try dishes', () => {
    render(<GastronomySection data={{ results: [EATERY] }} {...base()} />)
    act(() => container.querySelector('[data-tid="results.gastronomy.details"]').click())
    const text = dialog().textContent
    expect(text).toContain('Must try')
    expect(text).toContain('Kurobuta katsu')
    expect(text).toContain('Ebi fry')
    expect(text).toContain('A Tokyo institution.')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })

  it('renders the Michelin / world-renowned block only when such an item exists', () => {
    render(<GastronomySection data={{ results: [EATERY] }} {...base()} />)
    expect(container.querySelector('[data-tid="results.gastronomy.michelin"]')).toBeNull()
    render(<GastronomySection data={{ results: [EATERY, MICHELIN] }} {...base()} />)
    const block = container.querySelector('[data-tid="results.gastronomy.michelin"]')
    expect(block).not.toBeNull()
    expect(block.textContent).toContain('Sukiyabashi Jiro')
    expect(block.textContent).toContain('Michelin')
  })

  it('renders a street-food market card with +Add and View details', () => {
    render(<GastronomySection data={{ street_food_markets: [MARKET] }} {...base()} />)
    const text = container.textContent
    expect(text).toContain('Tsukiji Outer Market')
    expect(text).toContain('Fresh sushi')
    expect(container.querySelector('[data-tid="results.gastronomy.add"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="results.gastronomy.details"]')).not.toBeNull()
  })

  it('renders must-try dishes', () => {
    render(<GastronomySection data={{ must_try_dishes: [DISH] }} {...base()} />)
    const text = container.textContent
    expect(text).toContain('Monjayaki')
    expect(text).toContain('Tsukishima')
  })

  it('renders delivery apps with whichever external links are present', () => {
    render(<GastronomySection data={{ delivery_apps: [APP] }} {...base()} />)
    const app = container.querySelector('[data-tid="results.gastronomy.delivery-app"]')
    expect(app).not.toBeNull()
    expect(app.textContent).toContain('Uber Eats')
    const hrefs = [...app.querySelectorAll('a')].map(a => a.getAttribute('href'))
    expect(hrefs).toContain('https://ubereats.example/')
    expect(hrefs).toContain('https://play.google.com/store/apps/details?id=ubereats')
    expect(hrefs).toContain('https://apps.apple.com/app/ubereats')
    // info_url is null → no extra bogus link
    for (const a of app.querySelectorAll('a')) {
      expect(a.getAttribute('target')).toBe('_blank')
      expect(a.getAttribute('rel')).toBe('noopener noreferrer')
    }
  })
})

// The missing-cities "suspenders": on a multi-city trip, when a stopover
// returned zero gastronomy items the backend attaches `missing_cities`. The
// section must surface it at the top of its body so the gap is never silent;
// it must stay absent for a single-city / older-backend payload.
describe('Gastronomy section — missing-cities note', () => {
  const note = () => container.querySelector('[data-testid="missing-cities-note"]')

  it('shows the note when data.missing_cities is non-empty', () => {
    render(<GastronomySection data={{ results: [EATERY], missing_cities: ['Singapore'] }} {...base()} />)
    expect(note()).not.toBeNull()
    expect(note().textContent).toContain('No results found for Singapore')
    // the present city's card still renders alongside the note
    expect(container.textContent).toContain('Tonkatsu Maisen')
  })

  it('does not show the note when missing_cities is absent', () => {
    render(<GastronomySection data={{ results: [EATERY] }} {...base()} />)
    expect(note()).toBeNull()
  })
})

// Regression: the model can emit a list-typed field (dietary, must_try,
// specialties, highlights) as a bare string instead of an array. The old
// guard `x?.length > 0` passed for a non-empty string, so `.join` / `.map`
// threw and crashed the whole Results page when the section was opened.
// (installHook.js: "k.dietary.join is not a function"). The UI must coerce
// these to arrays and never crash on malformed model output.
describe('Gastronomy section — malformed (non-array) list fields', () => {
  it('renders an eatery whose dietary / must_try / highlights are bare strings without crashing', () => {
    const bad = { name: 'Street Ramen', kind: 'restaurant', cuisine: 'Japanese',
      dietary: 'Vegan', must_try: 'Shoyu ramen', highlights: 'Open late', city: 'Tokyo' }
    render(<GastronomySection data={{ results: [bad] }} {...base()} />)
    const text = container.textContent
    expect(text).toContain('Street Ramen')
    expect(text).toContain('Vegan')        // string coerced into the dietary pill
    expect(text).toContain('Shoyu ramen')  // string coerced into a must-try chip
  })

  it('opens the detail modal for a string-dietary eatery without crashing', () => {
    const bad = { name: 'Street Ramen', kind: 'restaurant', cuisine: 'Japanese',
      dietary: 'Vegan', must_try: 'Shoyu ramen', city: 'Tokyo' }
    render(<GastronomySection data={{ results: [bad] }} {...base()} />)
    act(() => container.querySelector('[data-tid="results.gastronomy.details"]').click())
    expect(dialog().textContent).toContain('Vegan')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })

  it('renders a market with string specialties and a dish with string dietary without crashing', () => {
    const badMarket = { name: 'Night Market', description: 'Stalls', city: 'Tokyo', specialties: 'Takoyaki' }
    const badDish = { name: 'Takoyaki', description: 'Octopus balls', dietary: 'Pescatarian' }
    render(<GastronomySection data={{ street_food_markets: [badMarket], must_try_dishes: [badDish] }} {...base()} />)
    const text = container.textContent
    expect(text).toContain('Night Market')
    expect(text).toContain('Takoyaki')
    expect(text).toContain('Pescatarian')
  })
})
