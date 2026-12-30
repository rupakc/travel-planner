// @vitest-environment node
import { describe, it, expect } from 'vitest'
import { cityCache } from './cityNames'
import { budgetTone, computePlanCost, computePlanCostBreakdown, countSelections, planBudgetStatus, planCostDetail, sameFlight, stopName, unknownNames, unplacedHotels, EMPTY_SELECTIONS, applyPlanAction } from './planHelpers'

const legFlight = (legIndex, price, airline = 'TestAir', flightNumber = 'TA1') => ({
  leg_index: legIndex,
  price_usd: price,
  outbound: { airline, flight_number: flightNumber, stops: 0 },
})

describe('sameFlight', () => {
  it('matches identical per-leg flights', () => {
    expect(sameFlight(legFlight(0, 100), legFlight(0, 100))).toBe(true)
  })

  it('distinguishes legs, prices and airlines', () => {
    expect(sameFlight(legFlight(0, 100), legFlight(1, 100))).toBe(false)
    expect(sameFlight(legFlight(0, 100), legFlight(0, 200))).toBe(false)
    expect(sameFlight(legFlight(0, 100, 'A'), legFlight(0, 100, 'B'))).toBe(false)
  })

  it('handles flat legacy flights and null', () => {
    const flat = { airline: 'X', flight_number: '1', price_usd: 50 }
    expect(sameFlight(flat, { ...flat })).toBe(true)
    expect(sameFlight(null, flat)).toBe(false)
    expect(sameFlight(flat, undefined)).toBe(false)
  })
})

describe('countSelections with multi-city flights', () => {
  it('counts each selected leg', () => {
    const sel = { ...EMPTY_SELECTIONS, flights: [legFlight(0, 100), legFlight(1, 90)] }
    expect(countSelections(sel)).toBe(2)
  })

  it('EMPTY_SELECTIONS counts zero and includes flights key', () => {
    expect(EMPTY_SELECTIONS.flights).toEqual([])
    expect(countSelections(EMPTY_SELECTIONS)).toBe(0)
  })
})

describe('computePlanCost with multi-city flights', () => {
  it('sums all leg prices', () => {
    const sel = { flights: [legFlight(0, 100), legFlight(1, 90), legFlight(2, 110)] }
    expect(computePlanCost(sel)).toBe(300)
  })

  it('ignores legs without prices and combines with hotel', () => {
    const sel = {
      flights: [legFlight(0, 100), { leg_index: 1 }],
      hotel: { total_price_usd: 500 },
    }
    expect(computePlanCost(sel)).toBe(600)
  })
})

describe('computePlanCostBreakdown', () => {
  const fullPlan = {
    ...EMPTY_SELECTIONS,
    flight: { price_usd: 900 },
    flights: [legFlight(0, 150), legFlight(1, 50)],
    hotel: { total_price_usd: 1400 },
    activities: [{ price_usd: 60 }, { price_usd: 40 }, { name: 'Free walk' }],
    sim: { price_usd: 25 },
  }

  it('splits the plan into categories, biggest cost first', () => {
    expect(computePlanCostBreakdown(fullPlan)).toEqual([
      { key: 'hotel', label: 'Hotel', amount: 1400 },
      { key: 'flights', label: 'Flights', amount: 1100 },
      { key: 'activities', label: 'Activities', amount: 100 },
      { key: 'sim', label: 'SIM / eSIM', amount: 25 },
    ])
  })

  it('parts always add up to computePlanCost', () => {
    const parts = computePlanCostBreakdown(fullPlan)
    expect(parts.reduce((t, p) => t + p.amount, 0)).toBe(computePlanCost(fullPlan))
  })

  it('leaves out categories with nothing priced', () => {
    const sel = { ...EMPTY_SELECTIONS, hotel: { total_price_usd: 300 }, activities: [{ name: 'Free walk' }] }
    expect(computePlanCostBreakdown(sel)).toEqual([{ key: 'hotel', label: 'Hotel', amount: 300 }])
  })

  it('is empty for an empty plan or missing selections', () => {
    expect(computePlanCostBreakdown(EMPTY_SELECTIONS)).toEqual([])
    expect(computePlanCostBreakdown(null)).toEqual([])
  })

  it('prices a nightly-rate hotel by the trip length', () => {
    const sel = { hotel: { price_per_night_usd: 100 } }
    const trip = { departure_date: '2027-04-01', return_date: '2027-04-05' }
    expect(computePlanCostBreakdown(sel, trip)).toEqual([{ key: 'hotel', label: 'Hotel', amount: 400 }])
  })

  it('never assumes seven nights: a nightly rate without dates has no price', () => {
    const sel = { hotel: { name: 'Lumen', price_per_night_usd: 100 } }
    expect(computePlanCostBreakdown(sel)).toEqual([])
    expect(planCostDetail(sel).unknown).toEqual([{ kind: 'hotel', label: 'Lumen', reason: 'no_dates' }])
  })

  it('accepts numeric strings and ignores prices that are not numbers', () => {
    const sel = { activities: [{ price_usd: '30' }, { price_usd: 'varies' }], sim: { price_usd: 'n/a' } }
    expect(computePlanCostBreakdown(sel)).toEqual([{ key: 'activities', label: 'Activities', amount: 30 }])
    expect(computePlanCost(sel)).toBe(30)
  })
})

describe('plan cost for the whole party', () => {
  const trip = { departure_date: '2027-04-01', return_date: '2027-04-07', num_travelers: 2, budget_usd: 3000 }
  const live = { price_usd: 1640, live_fare: true }
  const hotel = { name: 'Hotel Asakusa', price_per_night_usd: 140, total_price_usd: 840 }
  const acts = [{ name: 'Sumo morning', price_usd: 95 }, { name: 'Food walk', price_usd: 60 }]

  it('a live fare counts once, an AI fare and activities once per traveller, a hotel per room', () => {
    const sel = { flight: live, hotel, activities: acts }
    expect(computePlanCostBreakdown(sel, trip)).toEqual([
      { key: 'flights', label: 'Flights', amount: 1640 },
      { key: 'hotel', label: 'Hotel', amount: 840 },
      { key: 'activities', label: 'Activities', amount: 310 },
    ])
    expect(computePlanCost(sel, trip)).toBe(2790)
    expect(computePlanCost({ flight: { price_usd: 820 } }, trip)).toBe(1640)
    expect(computePlanCost({ hotel }, { ...trip, num_travelers: 4 })).toBe(1680)
  })

  it('the detail says who the total is for and what it rests on', () => {
    const d = planCostDetail({ flight: live, hotel, activities: acts }, trip)
    expect(d.party).toEqual({ travellers: 2, nights: 6, rooms: 1 })
    expect(d.perPerson).toBe(1395)
    expect(d.byEstimates).toBe(true)
    expect(d.assumptions).toEqual(['rooms_default'])
    expect(planCostDetail({ flight: live }, trip).byEstimates).toBe(false)
    expect(planCostDetail({ flight: live }, { ...trip, num_travelers: 1 }).perPerson).toBeNull()
  })

  it('an item without a price is listed, never counted as $0', () => {
    const d = planCostDetail({ flight: live, activities: [...acts, { name: 'Tea ceremony' }] }, trip)
    expect(d.total).toBe(1950)
    expect(d.unknown).toEqual([{ kind: 'activity', label: 'Tea ceremony', reason: 'no_price' }])
  })
})

describe('planBudgetStatus', () => {
  const trip = { departure_date: '2027-04-01', return_date: '2027-04-07', num_travelers: 2, budget_usd: 3000 }

  it('under budget only when every item has a price, and says "by estimates"', () => {
    expect(planBudgetStatus({ flight: { price_usd: 1000 } }, trip)).toEqual({ status: 'under', amount: 1000, label: '$1,000 under budget, by estimates' })
  })
  it('a missing price means we cannot tell, not "under"', () => {
    const s = planBudgetStatus({ flight: { price_usd: 1000 }, activities: [{ name: 'Tea ceremony' }] }, trip)
    expect(s.status).toBe('unknown')
    expect(s.label).toBe('Budget: cannot tell yet, 1 item has no price')
  })
  it('already above the budget is over, whatever is missing', () => {
    const s = planBudgetStatus({ flight: { price_usd: 1600 }, activities: [{ name: 'Tea ceremony' }] }, trip)
    expect(s).toEqual({ status: 'over', amount: 200, label: '$200 over budget, by estimates' })
  })
  it('a live fare alone is not an estimate', () => {
    expect(planBudgetStatus({ flight: { price_usd: 3200, live_fare: true } }, trip).label).toBe('$200 over budget')
  })
  it('the budget is the party total: the same fare fits for one and not for two', () => {
    const sel = { flight: { price_usd: 1600 } }
    expect(planBudgetStatus(sel, { ...trip, num_travelers: 1 }).status).toBe('under')
    expect(planBudgetStatus(sel, trip).status).toBe('over')
  })
  it('null without a budget or without anything to judge', () => {
    expect(planBudgetStatus({ flight: { price_usd: 100 } }, { num_travelers: 2 })).toBeNull()
    expect(planBudgetStatus({}, trip)).toBeNull()
    expect(planBudgetStatus(null, null)).toBeNull()
  })
  it('each status has its own tone', () => {
    expect(new Set(['under', 'over', 'unknown'].map((s) => budgetTone(s))).size).toBe(3)
    expect(new Set(['under', 'over', 'unknown'].map((s) => budgetTone(s, true))).size).toBe(3)
  })
})

describe('walking tours selections', () => {
  it('countSelections counts walking tours', () => {
    const sel = { ...EMPTY_SELECTIONS, walking_tours: [{ url: 'https://a.example/1' }, { url: 'https://a.example/2' }] }
    expect(countSelections(sel)).toBe(2)
  })

  it('EMPTY_SELECTIONS has walking_tours: []', () => {
    expect(EMPTY_SELECTIONS.walking_tours).toEqual([])
  })
})

describe('gastronomy selections', () => {
  it('countSelections counts gastronomy items', () => {
    const sel = { ...EMPTY_SELECTIONS, gastronomy: [{ name: 'Tonkatsu' }, { name: 'Tsukiji Market' }] }
    expect(countSelections(sel)).toBe(2)
  })

  it('EMPTY_SELECTIONS has gastronomy: []', () => {
    expect(EMPTY_SELECTIONS.gastronomy).toEqual([])
  })

  it('applyPlanAction adds and removes a gastronomy item (list field, deduped by name)', () => {
    let s = applyPlanAction(EMPTY_SELECTIONS, { action: 'add', field: 'gastronomy', data: { name: 'Tonkatsu' } })
    expect(s.gastronomy).toHaveLength(1)
    s = applyPlanAction(s, { action: 'add', field: 'gastronomy', data: { name: 'Tonkatsu' } })
    expect(s.gastronomy).toHaveLength(1)
    s = applyPlanAction(s, { action: 'remove', field: 'gastronomy', data: { name: 'Tonkatsu' } })
    expect(s.gastronomy).toEqual([])
  })
})

describe('from the independent review', () => {
  const trip = { departure_date: '2027-04-01', return_date: '2027-04-07', num_travelers: 2, budget_usd: 3000 }
  const t = (key, opts) => ({ 'cost.cat.flights': 'Flights', 'cost.cat.hotel': 'Hotel', 'cost.cat.activities': 'Activities', 'cost.cat.sim': 'SIM / eSIM' })[key] ?? opts?.defaultValue

  it('"all estimates" only when no live fare is among the prices', () => {
    expect(planCostDetail({ flight: { price_usd: 800 }, hotel: { price_per_night_usd: 100 } }, trip)).toMatchObject({ byEstimates: true, allEstimates: true })
    expect(planCostDetail({ flight: { price_usd: 1640, live_fare: true }, hotel: { price_per_night_usd: 100 } }, trip)).toMatchObject({ byEstimates: true, allEstimates: false })
    expect(planCostDetail({ flight: { price_usd: 1640, live_fare: true } }, trip)).toMatchObject({ byEstimates: false, allEstimates: false })
  })

  it('names unpriced items once, in the reader\'s words, never the English fallback', () => {
    const d = planCostDetail({ flights: [{ price_usd: null }, { price_usd: 'x' }], hotel: {}, activities: [{ name: 'Tea ceremony' }] }, trip)
    expect(unknownNames(d.unknown, t)).toEqual(['Flights', 'Hotel', 'Tea ceremony'])
    expect(unknownNames(null, t)).toEqual([])
  })

  describe('multi-city stays', () => {
    const multi = { departure_date: '2027-04-01', return_date: '2027-04-08', num_travelers: 2, budget_usd: 3000, destinations: ['Paris, France', 'FCO'], destination_nights: [3, null] }
    const tt = (key, opts) => ({ 'cost.stayIn': `stay in ${opts?.city} (no hotel picked)`, 'cost.stayNoHotel': 'a stay with no hotel picked' })[key] ?? t(key, opts)
    const lumen = { name: 'Lumen', city: 'Paris', price_per_night_usd: 150 }

    it('prices the hotel for its own city and names the city without one', () => {
      const d = planCostDetail({ flight: { price_usd: 400 }, hotel: lumen }, multi)
      // 400 × 2 + 150 × 3 nights × 1 room; Rome's 4 nights have no price
      expect(d.total).toBe(1250)
      expect(d.parts).toEqual([{ key: 'flights', label: 'Flights', amount: 800, lines: expect.any(Array) }, { key: 'hotel', label: 'Hotel', amount: 450, lines: expect.any(Array) }])
      expect(unknownNames(d.unknown, tt)).toEqual(['stay in FCO (no hotel picked)'])
      // the stop is an airport code: named as a city once it is looked up
      expect(unknownNames(d.unknown, tt, (v) => (v === 'FCO' ? 'Rome' : v))).toEqual(['stay in Rome (no hotel picked)'])
      expect(unplacedHotels(d.unknown, tt)).toEqual([])
      expect(planBudgetStatus({ flight: { price_usd: 400 }, hotel: lumen }, multi)).toMatchObject({ status: 'unknown' })
      expect(computePlanCostBreakdown({ hotel: lumen }, multi)).toEqual([{ key: 'hotel', label: 'Hotel', amount: 450 }])
    })

    it('a hotel in no city of the trip is named, and the other stays are not guessed', () => {
      const d = planCostDetail({ hotel: { name: 'Namba', city: 'Osaka', price_per_night_usd: 100 } }, multi)
      expect(d.total).toBe(0)
      expect(d.unknown).toEqual([{ kind: 'hotel', label: 'Namba', reason: 'city_not_in_trip' }])
      expect(unplacedHotels(d.unknown, tt)).toEqual(['Namba'])
      expect(unplacedHotels(planCostDetail({ hotel: { price_per_night_usd: 100 } }, multi).unknown, tt)).toEqual(['Hotel'])
      expect(unplacedHotels(null, tt)).toEqual([])
    })

    it('says which stop when the trip comes to a city twice, so two stays in Rome can be told apart', () => {
      const t2 = (key, opts) => (key === 'cost.stayInStop' ? `stay in ${opts.city}, stop ${opts.stop} of the trip (no hotel picked)` : tt(key, opts))
      const twice = { ...multi, destinations: ['Rome, Italy', 'Florence', 'Rome, Italy'], destination_nights: [1, null, null] }
      const d = planCostDetail({ hotel: { name: 'Sole', city: 'Rome', price_per_night_usd: 100 } }, twice)
      expect(d.total).toBe(100)
      expect(unknownNames(d.unknown, t2)).toEqual(['stay in Florence (no hotel picked)', 'stay in Rome, stop 3 of the trip (no hotel picked)'])
    })

    it('without a name lookup it uses the cities already looked up (the printed plan), never a bare code when it knows better', () => {
      const d = planCostDetail({ hotel: { ...lumen, stop_index: 0 } }, multi)
      cityCache.set('FCO', 'Rome')
      try {
        expect(unknownNames(d.unknown, tt)).toEqual(['stay in Rome (no hotel picked)'])
        expect(stopName('FCO')).toBe('Rome')
      } finally { cityCache.delete('FCO') }
      expect(unknownNames(d.unknown, tt)).toEqual(['stay in FCO (no hotel picked)'])
    })

    it('names a stop as people say it', () => {
      expect(stopName('Rome, Italy')).toBe('Rome')
      expect(stopName('FCO', () => null)).toBe('FCO')
      expect(stopName('FCO', () => 'Rome, Italy')).toBe('Rome')
      expect(stopName(undefined)).toBe('')
      expect(unknownNames([{ kind: 'hotel', reason: 'no_hotel', city: '' }], tt)).toEqual(['a stay with no hotel picked'])
    })
  })

  it('"cannot tell" has no pill colours', () => {
    expect(budgetTone('unknown')).not.toMatch(/bg-/)
    expect(budgetTone('unknown', true)).not.toMatch(/bg-/)
  })

  describe('applyPlanAction (shared co-pilot plan_action reducer)', () => {
    it('sets a single-item field (hotel/flight/sim)', () => {
      const out = applyPlanAction(EMPTY_SELECTIONS, { action: 'set', field: 'hotel', data: { name: 'Park' } })
      expect(out.hotel).toEqual({ name: 'Park' })
    })
    it('adds to a list field and dedupes by name', () => {
      let s = applyPlanAction(EMPTY_SELECTIONS, { action: 'add', field: 'activities', data: { name: 'Market tour' } })
      expect(s.activities).toHaveLength(1)
      s = applyPlanAction(s, { action: 'add', field: 'activities', data: { name: 'Market tour' } })
      expect(s.activities).toHaveLength(1) // not added twice
    })
    it('dedupes tips by title and itinerary_slots by key', () => {
      let s = applyPlanAction(EMPTY_SELECTIONS, { action: 'add', field: 'tips', data: { title: 'Carry cash' } })
      s = applyPlanAction(s, { action: 'add', field: 'tips', data: { title: 'Carry cash' } })
      expect(s.tips).toHaveLength(1)
    })
    it('removes a named item and clears a field or all', () => {
      let s = { ...EMPTY_SELECTIONS, activities: [{ name: 'A' }, { name: 'B' }], hotel: { name: 'H' } }
      s = applyPlanAction(s, { action: 'remove', field: 'activities', data: { name: 'A' } })
      expect(s.activities).toEqual([{ name: 'B' }])
      s = applyPlanAction(s, { action: 'clear', field: 'hotel' })
      expect(s.hotel).toBeNull()
      s = applyPlanAction(s, { action: 'clear', field: 'all' })
      expect(s).toEqual(EMPTY_SELECTIONS)
    })
    it('returns the input unchanged for an unknown action', () => {
      const s = { ...EMPTY_SELECTIONS }
      expect(applyPlanAction(s, { action: 'nope', field: 'hotel' })).toBe(s)
    })
  })
})

// ── Phase 4c: a ground transport selection ─────────────────────────────────
describe('transport selection in My Plan', () => {
  const topt = (amount, per = 'party') => ({
    from: 'London', to: 'Paris', mode: 'train',
    price: { amount, currency: 'USD', per, basis: 'estimate' },
  })

  it('countSelections counts a transport item', () => {
    expect(countSelections({ ...EMPTY_SELECTIONS, transport: [topt(90)] })).toBe(1)
  })

  it('computePlanCost includes a transport selection', () => {
    expect(computePlanCost({ transport: [topt(90)] })).toBe(90)
  })

  it('planCostDetail shows a Transport cost part', () => {
    const detail = planCostDetail({ transport: [topt(90)] })
    const part = detail.parts.find((p) => p.key === 'transport')
    expect(part).toBeTruthy()
    expect(part.amount).toBe(90)
  })
})
