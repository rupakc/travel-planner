import { describe, expect, it } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'
import {
  BUDGET_KINDS, CHEAPEST_SHOWN, budgetFitOf, eventPriceFloor, inPlan, itemPartyCost, judgeItem,
  resultsWithinBudget, sectionWithinBudget, splitByBudget,
} from './budgetFit'
import { cityCache } from './cityNames'
import { buildBestValuePackage } from './bestValuePackage'
import { defaultAllocation, fitResults } from './budgetPlanner'

// The same hand-worked cases as the server (backend/tests/test_budget_fit.py)
const FIXTURE = path.resolve(__dirname, '../../../backend/tests/fixtures/budget_fit/cases.json')
const { cases: CASES, event_prices: EVENT_PRICES } = JSON.parse(fs.readFileSync(FIXTURE, 'utf8'))

// 2 travellers, 7 nights, one room, $1,500 for everything
const SEARCH = { departure_date: '2027-04-01', return_date: '2027-04-08', num_travelers: 2, budget_usd: 1500 }
const hotel = (name, nightly, extra = {}) => ({ name, price_per_night_usd: nightly, ...extra })
const GRAND = hotel('Grand', 600) // 4,200: over
const PALACE = hotel('Palace', 900) // 6,300: over
const RITZ = hotel('Ritz', 700) // 4,900: over
const TOWER = hotel('Tower', 650) // 4,550: over
const INN = hotel('Inn', 100) // 700: within
const MYSTERY = { name: 'Mystery' } // no price: unknown

describe('the shared cases', () => {
  it('has them', () => expect(CASES.length).toBeGreaterThan(30))
  for (const c of CASES) {
    it(c.name, () => {
      const out = judgeItem(c.kind, c.item, c.search)
      if (c.fit === null) expect(out).toBeNull()
      else expect(out).toEqual({ fit: c.fit, cost: c.cost })
    })
  }
  for (const row of EVENT_PRICES) it(`event price ${JSON.stringify(row.text)}`, () => expect(eventPriceFloor(row.text)).toBe(row.floor))
  it('never reads a price from a number or junk', () => {
    for (const junk of [30, null, undefined, true, ['$30'], { usd: 30 }, `$${'9'.repeat(90)}`]) expect(eventPriceFloor(junk)).toBeNull()
  })
})

describe('multi-city hotels are judged for their own city (web budgetFit)', () => {
  const MC = { ...SEARCH, destinations: ['Paris', 'Rome'] } // 7 nights → Paris 4, Rome 3
  it('a placed hotel is judged per-city: over by its own nights, affordable within, unplaceable unknown', () => {
    expect(itemPartyCost('hotel', hotel('P', 900, { city: 'Paris' }), MC)).toBe(3600) // 900×4×1, not ×7
    expect(judgeItem('hotel', hotel('P', 900, { city: 'Paris' }), MC)).toEqual({ fit: 'over', cost: 3600 })
    expect(judgeItem('hotel', hotel('P', 150, { city: 'Paris' }), MC)).toEqual({ fit: 'within', cost: 600 })
    expect(judgeItem('hotel', hotel('O', 150, { city: 'Osaka' }), MC)).toEqual({ fit: 'unknown', cost: null })
  })
  it('stops saved as airport codes are matched through the cities already looked up, else by stop_index', () => {
    const codes = { ...MC, destinations: ['CDG', 'FCO'] }
    const h = hotel('R', 120, { city: 'Rome' }) // no match to CDG/FCO by name, no stop_index
    expect(judgeItem('hotel', h, codes)).toEqual({ fit: 'unknown', cost: null })
    cityCache.set('FCO', 'Rome')
    try {
      // Rome = stop 1 = 3 nights: 120×3×1 = 360, within 1,500
      expect(itemPartyCost('hotel', h, codes)).toBe(360)
      // the server's stop_index also places it (Rome is stop 1)
      expect(itemPartyCost('hotel', hotel('R', 120, { stop_index: 1 }), codes)).toBe(360)
    } finally { cityCache.delete('FCO') }
  })
})

describe('budgetFitOf: the server verdict, else ours', () => {
  it('takes the verdict the server wrote', () => {
    // The server knows more (say, the nights of this city): its word stands
    expect(budgetFitOf('hotel', { ...INN, budget_fit: 'over', budget_fit_cost: 9000 }, SEARCH)).toEqual({ fit: 'over', cost: 9000 })
    expect(budgetFitOf('hotel', { ...GRAND, budget_fit: 'unknown' }, SEARCH).fit).toBe('unknown')
  })
  it('works it out when an older server sent none, or sent junk', () => {
    expect(budgetFitOf('hotel', GRAND, SEARCH)).toEqual({ fit: 'over', cost: 4200 })
    expect(budgetFitOf('hotel', { ...GRAND, budget_fit: 'cheap' }, SEARCH)).toEqual({ fit: 'over', cost: 4200 })
    expect(budgetFitOf('hotel', INN, SEARCH)).toEqual({ fit: 'within', cost: 700 })
  })
  it('judges nothing without a budget, whatever the item says', () => {
    for (const search of [null, {}, { ...SEARCH, budget_usd: null }, { ...SEARCH, budget_usd: 0 }, { ...SEARCH, budget_usd: 'lots' }]) {
      expect(budgetFitOf('hotel', { ...GRAND, budget_fit: 'over' }, search)).toBeNull()
      expect(judgeItem('hotel', GRAND, search)).toBeNull()
    }
  })
  it('never throws on junk', () => {
    for (const item of [null, undefined, 3, 'x', [], { price_per_night_usd: NaN }, { price_usd: Infinity }]) {
      for (const kind of [...Object.values(BUDGET_KINDS), 'sim', undefined]) {
        expect(itemPartyCost(kind, item, SEARCH)).toBeNull()
      }
    }
  })
})

describe('splitByBudget: the default view', () => {
  it('hides only what alone costs more than the whole budget', () => {
    const out = splitByBudget('hotel', [GRAND, INN, MYSTERY, PALACE], SEARCH)
    expect(out.shown).toEqual([INN, MYSTERY])
    expect(out).toMatchObject({ hidden: 2, over: 2, allOver: false })
  })
  it('keeps an item without a price on screen', () => {
    expect(splitByBudget('hotel', [GRAND, MYSTERY], SEARCH)).toMatchObject({ shown: [MYSTERY], hidden: 1, allOver: false })
  })
  it('shows everything once the traveller asks', () => {
    const out = splitByBudget('hotel', [GRAND, INN, PALACE], SEARCH, { revealed: true })
    expect(out).toMatchObject({ shown: [GRAND, INN, PALACE], hidden: 0, over: 2, allOver: false })
  })
  it('never hides what is in My Plan', () => {
    const out = splitByBudget('hotel', [GRAND, INN, PALACE], SEARCH, { selections: { hotel: { name: 'Grand' } } })
    expect(out).toMatchObject({ shown: [GRAND, INN], hidden: 1, over: 2 })
  })
  it('never hides a place the traveller asked for by name', () => {
    const asked = { name: 'Private dinner', price_usd: 900, from_link: true }
    const heli = { name: 'Helicopter', price_usd: 800 }
    const tea = { name: 'Tea', price_usd: 45 }
    expect(splitByBudget('activity', [asked, heli, tea], SEARCH)).toMatchObject({ shown: [asked, tea], hidden: 1, over: 2 })
  })
  it('keeps the cheapest few, in list order, when not one fits', () => {
    const out = splitByBudget('hotel', [PALACE, GRAND, RITZ, TOWER], SEARCH)
    expect(CHEAPEST_SHOWN).toBe(3)
    expect(out.shown).toEqual([GRAND, RITZ, TOWER])
    expect(out).toMatchObject({ hidden: 1, over: 4, allOver: true })
    expect(splitByBudget('hotel', [PALACE, GRAND], SEARCH)).toMatchObject({ shown: [PALACE, GRAND], hidden: 0, over: 2, allOver: true })
  })
  it('is not "nothing fits" while an item of unknown price is there', () => {
    expect(splitByBudget('hotel', [PALACE, GRAND, MYSTERY], SEARCH).allOver).toBe(false)
  })
  it('changes nothing without a budget, or when all fits', () => {
    const list = [GRAND, INN]
    expect(splitByBudget('hotel', list, { ...SEARCH, budget_usd: null })).toEqual({ shown: list, hidden: 0, over: 0, allOver: false })
    expect(splitByBudget('hotel', [INN], SEARCH)).toEqual({ shown: [INN], hidden: 0, over: 0, allOver: false })
    expect(splitByBudget('hotel', null, SEARCH).shown).toEqual([])
  })
})

describe('inPlan', () => {
  const fare = { price_usd: 800, outbound: { airline: 'ANA', flight_number: 'NH9' } }
  it('knows each kind of selection', () => {
    expect(inPlan('flight', fare, { flight: { ...fare } })).toBe(true)
    expect(inPlan('flight', { ...fare, leg_index: 1 }, { flights: [{ ...fare, leg_index: 1 }] })).toBe(true)
    expect(inPlan('flight', fare, { flights: [{ ...fare, leg_index: 1 }] })).toBe(false)
    expect(inPlan('activity', { name: 'Tea' }, { activities: [{ name: 'Tea' }] })).toBe(true)
    expect(inPlan('place', { name: 'Shrine' }, { places_to_see: [{ name: 'Shrine' }] })).toBe(true)
    expect(inPlan('event', { name: 'Gala' }, { events: [{ name: 'Gala' }] })).toBe(true)
    expect(inPlan('event', { name: 'Gala' }, { activities: [{ name: 'Gala' }] })).toBe(false)
    expect(inPlan('hotel', GRAND, null)).toBe(false)
  })
})

describe('sectionWithinBudget', () => {
  it('returns the section as it is when nothing is over', () => {
    const data = { results: [INN] }
    expect(sectionWithinBudget('hotels', data, SEARCH)).toEqual({ data, hidden: 0, over: 0, allOver: false })
    expect(sectionWithinBudget('hotels', data, SEARCH).data).toBe(data)
    expect(sectionWithinBudget('visa', { results: [GRAND] }, SEARCH).hidden).toBe(0)
    expect(sectionWithinBudget('hotels', { error: 'x', results: [GRAND] }, SEARCH).hidden).toBe(0)
  })
  it('keeps the rest of the section', () => {
    const data = { results: [GRAND, INN], verification: { level: 'partial' }, source: 'ai' }
    const out = sectionWithinBudget('hotels', data, SEARCH)
    expect(out.data).toEqual({ ...data, results: [INN] })
    expect(data.results).toHaveLength(2) // the section itself is never changed
  })
  it('judges each kind by its own price', () => {
    expect(sectionWithinBudget('activities', { results: [{ name: 'Heli', price_usd: 800 }, { name: 'Tea', price_usd: 45 }] }, SEARCH).hidden).toBe(1)
    expect(sectionWithinBudget('places_to_see', { results: [{ name: 'Island', admission_fee_usd: 760 }, { name: 'Shrine', admission_fee_usd: 0 }] }, SEARCH).hidden).toBe(1)
    expect(sectionWithinBudget('events', { results: [{ name: 'Gala', price: '$800' }, { name: 'Fest', price: 'Varies' }] }, SEARCH).hidden).toBe(1)
    expect(sectionWithinBudget('flights', { results: [{ price_usd: 1600, live_fare: true }, { price_usd: 700 }] }, SEARCH).hidden).toBe(1)
  })
  it('splits a multi-city flight search leg by leg', () => {
    const cheap = { leg_index: 0, price_usd: 100 }
    const dear = { leg_index: 0, price_usd: 800 }
    const only = { leg_index: 1, price_usd: 900 }
    const data = { legs: [{ leg_index: 0, results: [dear, cheap] }, { leg_index: 1, results: [only] }], results: [dear, cheap, only] }
    const out = sectionWithinBudget('flights', data, SEARCH)
    // Leg 1 keeps its cheapest fare; leg 2 has nothing that fits, so its only fare stays
    expect(out.data.legs.map((l) => l.results)).toEqual([[cheap], [only]])
    expect(out.data.results).toEqual([cheap, only])
    expect(out).toMatchObject({ hidden: 1, over: 2, allOver: false })
  })
})

describe('resultsWithinBudget: what the helpers read', () => {
  const results = {
    hotels: { results: [GRAND, INN, MYSTERY] },
    activities: { results: [{ name: 'Heli', price_usd: 800 }, { name: 'Tea', price_usd: 45 }] },
    flights: { results: [{ price_usd: 1600, live_fare: true, outbound: { airline: 'A' } }, { price_usd: 700, outbound: { airline: 'B' } }] },
    weather: { days: [] },
  }
  it('drops what is over and keeps everything else as it was', () => {
    const out = resultsWithinBudget(results, SEARCH)
    expect(out.hotels.results).toEqual([INN, MYSTERY])
    expect(out.activities.results.map((a) => a.name)).toEqual(['Tea'])
    expect(out.flights.results.map((f) => f.price_usd)).toEqual([700])
    expect(out.weather).toBe(results.weather)
  })
  it('is the same object when nothing changes', () => {
    expect(resultsWithinBudget(results, { ...SEARCH, budget_usd: null })).toBe(results)
    const fine = { hotels: { results: [INN] } }
    expect(resultsWithinBudget(fine, SEARCH)).toBe(fine)
    expect(resultsWithinBudget(null, SEARCH)).toBeNull()
  })
  it('empties a list in which nothing fits, unless asked to keep it', () => {
    const dear = { hotels: { results: [GRAND, PALACE] } }
    expect(resultsWithinBudget(dear, SEARCH).hotels.results).toEqual([])
    expect(resultsWithinBudget(dear, SEARCH, { keepWhenAllOver: true })).toBe(dear)
  })
  it('the best-value package never picks a hotel that is hidden', () => {
    const sd = { ...SEARCH, origin: 'NYC', destination: 'Tokyo' }
    const dearButLoved = hotel('Grand', 600, { star_rating: 3, review_score: 9.9 })
    const plain = hotel('Inn', 100, { star_rating: 3, review_score: 8 })
    const all = { hotels: { results: [dearButLoved, plain] } }
    expect(buildBestValuePackage(resultsWithinBudget(all, sd), sd).selections.hotel.name).toBe('Inn')
    // and never one at all when not a single hotel fits
    const none = buildBestValuePackage(resultsWithinBudget({ hotels: { results: [dearButLoved] } }, sd), sd)
    expect(none?.selections?.hotel ?? null).toBeNull()
  })
  it('the best-value package never picks an activity that is hidden', () => {
    const sd = { ...SEARCH, origin: 'NYC', destination: 'Tokyo' }
    const all = { hotels: { results: [INN] }, activities: { results: [{ name: 'Helicopter', price_usd: 800, similarity_score: 0.99 }] } }
    // Left to itself the package takes the best-matching activity, whatever it costs
    expect(buildBestValuePackage(all, sd).selections.activities.map((a) => a.name)).toEqual(['Helicopter'])
    expect(buildBestValuePackage(resultsWithinBudget(all, sd), sd).selections.activities).toEqual([])
  })
  it('the Budget planner counts the hotels on screen', () => {
    const shown = resultsWithinBudget({ hotels: { results: [GRAND, PALACE, INN] } }, SEARCH, { keepWhenAllOver: true })
    const allocation = defaultAllocation(SEARCH, shown)
    expect(allocation.stay).toBe(700) // the median of what is shown, not of a $4,200 stay
    expect(fitResults(shown, allocation, SEARCH).hotels).toMatchObject({ count: 1, total: 1 })
  })
})
