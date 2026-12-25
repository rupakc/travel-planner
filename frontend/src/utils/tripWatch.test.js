// @vitest-environment node
import { describe, it, expect } from 'vitest'
import {
  groupTotals, totalDifference, tripPreview, tripUnpriced, isWatchablePlan, percent, rowBadge, rowPrice, tripReplanFare, tripRows,
  tripWatchingLabel, whatChanged,
} from './tripWatch'
import { computePlanCost, costHow, planCostDetail, unknownNames } from './planHelpers'
import { computeTripCost } from './tripCost'

const row = (over) => ({
  id: 'x', type: 'other', group: 'other', label: 'X', live: false, price: 10, currency: 'USD',
  in_total: true, status: 'estimate', ...over,
})
const FLIGHT = row({ id: 'flight', type: 'flight', group: 'flights', label: 'Flights', live: true, status: 'ok', price: 542, previous_price: 612, delta: -70 })
const HOTEL = row({ id: 'hotel', type: 'hotel', group: 'stay', label: 'Lumen Hotel', live: true, status: 'ok', price: 356, previous_price: 398, delta: -42 })
const SIM = row({ id: 'sim', label: 'SIM / eSIM', price: 13 })

describe('tripRows', () => {
  it('prefers the latest breakdown, else the frozen components', () => {
    expect(tripRows({ last_observation: { breakdown: [FLIGHT] }, subject: { components: [SIM] } })).toEqual([FLIGHT])
    expect(tripRows({ subject: { components: [SIM] } })).toEqual([SIM])
    expect(tripRows(null)).toEqual([])
  })
})

describe('groupTotals', () => {
  it('sums USD parts per group in a fixed order and skips parts outside the total', () => {
    const eur = row({ id: 'a', type: 'activity', group: 'activities', price: 50, currency: 'EUR', in_total: false })
    const g = groupTotals([SIM, HOTEL, FLIGHT, eur])
    expect(g.map(x => [x.key, x.amount])).toEqual([['flights', 542], ['stay', 356], ['other', 13]])
    expect(g.reduce((t, x) => t + x.share, 0)).toBeCloseTo(1)
  })
  it('formats tiny shares', () => {
    expect(percent(0.001)).toBe('<1%')
    expect(percent(0.426)).toBe('43%')
  })
})

describe('rowBadge and rowPrice', () => {
  it('labels live, estimate and degraded parts', () => {
    expect(rowBadge(FLIGHT).label).toBe('Live')
    expect(rowBadge(SIM).label).toBe('Estimate')
    expect(rowBadge(SIM).title).toMatch(/never trigger alerts/)
    expect(rowBadge({ ...HOTEL, status: 'unavailable' }).label).toBe('Unavailable')
    expect(rowBadge({ ...HOTEL, status: 'error' }).label).toBe('Not checked')
    expect(rowBadge({ ...HOTEL, status: 'stale' }).label).toBe('Live · earlier check')
  })
  it('shows a non-USD estimate in its own currency', () => {
    expect(rowPrice(row({ price: 24, currency: 'EUR' }))).toBe('€24')
    expect(rowPrice(FLIGHT)).toBe('$542')
  })
})

describe('whatChanged', () => {
  const w = (rows, n = 2) => ({ check_count: n, last_observation: { breakdown: rows } })
  it('names the live groups that moved, biggest drop first', () => {
    expect(whatChanged(w([HOTEL, FLIGHT, SIM]))).toBe('Last check: flights −$70, hotel −$42.')
  })
  it('groups activities and ignores estimates', () => {
    const a1 = row({ id: 'a1', type: 'activity', group: 'activities', live: true, status: 'ok', delta: -5 })
    const a2 = row({ id: 'a2', type: 'activity', group: 'activities', live: true, status: 'ok', delta: -7 })
    expect(whatChanged(w([a1, a2, { ...SIM, delta: -3 }]))).toBe('Last check: activities −$12.')
  })
  it('says when nothing moved and names parts it could not price', () => {
    const gone = { ...HOTEL, status: 'unavailable', delta: 0 }
    expect(whatChanged(w([{ ...FLIGHT, delta: 0 }, gone])))
      .toBe('Last check: no live price moved. Couldn’t price Lumen Hotel — kept the last live price.')
  })
  it('is null before the first re-check', () => {
    expect(whatChanged(w([FLIGHT], 1))).toBeNull()
    expect(whatChanged({})).toBeNull()
  })
})

describe('labels and plans', () => {
  it('reads "Watching · $2,140"', () => {
    expect(tripWatchingLabel({ status: 'active', last_price: 2140 })).toBe('Watching · $2,140')
    expect(tripWatchingLabel({ status: 'paused', last_price: 2140 })).toBe('Watch paused')
  })
  it('watches saved plans that have not departed', () => {
    const now = new Date('2026-11-05T00:00:00Z')
    expect(isWatchablePlan({ id: 3, search_data: { departure_date: '2026-12-10' } }, now)).toBe(true)
    expect(isWatchablePlan({ id: 3, search_data: { departure_date: '2026-11-05' } }, now)).toBe(false)
    expect(isWatchablePlan({ search_data: { departure_date: '2026-12-10' } }, now)).toBe(false)
  })
  it('re-plans from the live flight route', () => {
    const fare = { origin_label: 'Berlin', destination_label: 'Lisbon' }
    expect(tripReplanFare({ subject: { components: [{ type: 'flight', subject: fare }] } })).toBe(fare)
    expect(tripReplanFare({ subject: { components: [SIM] } })).toBeNull()
  })
})

// The family of the backend's own test (test_price_source_trip.py FAMILY):
// 3 travellers (2 adults and an infant), 4 nights, 2 rooms. By hand:
// flight 450 × 3 = 1,350; hotel 110 × 4 × 2 = 880; activities 30 × 3 +
// 19.99 × 3 = 149.97; SIM 13; "Fado night" has no price. Total 2,392.97.
const FAMILY = { departure_date: '2099-12-10', return_date: '2099-12-14', num_travelers: 3, adults: 2, infants: 1 }
const FAMILY_PLAN = {
  flight: { airline: 'TAP', price_usd: 450 },
  hotel: { name: 'Lumen Hotel', price_per_night_usd: 110 },
  activities: [
    { name: 'Jeronimos Monastery', price_usd: 30 },
    { name: 'Tram 28 ride', price_usd: '19.99' },
    { name: 'Fado night', price_usd: 'varies' },
  ],
  sim: { provider: 'Airalo', price_usd: 13 },
}

describe('tripPreview', () => {
  it('prices the plan exactly as My Plan does: one ledger, one total', () => {
    const preview = tripPreview(FAMILY_PLAN, FAMILY)
    const ledger = computeTripCost({ search: FAMILY, selections: FAMILY_PLAN })
    expect(preview.total).toBe(2392.97)
    expect(preview.total).toBe(ledger.total.lo)
    expect(preview.total).toBe(computePlanCost(FAMILY_PLAN, FAMILY))
    expect(preview.parts.map(p => [p.key, p.label, p.amount, p.tracked])).toEqual([
      ['flights', 'Flights', 1350, true],
      ['hotel', 'Hotel', 880, false],
      ['activities', 'Activities', 149.97, false],
      ['sim', 'SIM / eSIM', 13, false],
    ])
    expect(preview.party).toEqual({ travellers: 3, nights: 4, rooms: 2 })
    // each part is My Plan's own part, not a second sum
    const mine = planCostDetail(FAMILY_PLAN, FAMILY)
    for (const p of preview.parts) expect(p.cost).toEqual(mine.parts.find(m => m.key === p.key))
  })
  it('names an item without a price; it is never counted as $0', () => {
    const preview = tripPreview(FAMILY_PLAN, FAMILY)
    expect(preview.unknown).toEqual([{ kind: 'activity', label: 'Fado night', reason: 'no_price' }])
    expect(tripPreview({ activities: [{ name: 'Free walk' }] }, FAMILY).parts).toEqual([])
    expect(tripPreview({ activities: [{ name: 'Free walk' }] }, FAMILY).unknown).toHaveLength(1)
  })
  it('a live fare is already for everyone; an AI-written fare is per person', () => {
    const live = tripPreview({ flight: { price_usd: 1640, live_fare: true } }, FAMILY)
    expect(live.parts[0].amount).toBe(1640)
    expect(tripPreview({ flight: { price_usd: 1640 } }, FAMILY).parts[0].amount).toBe(4920)
  })
  it('multi-city legs are not said to be tracked as the cheapest fare', () => {
    const parts = tripPreview({ flights: [{ price_usd: 100 }, { price_usd: 150 }] }, { ...FAMILY, num_travelers: 2 }).parts
    expect(parts.map(p => [p.amount, p.tracked])).toEqual([[500, false]])
  })
})

describe('tripUnpriced', () => {
  it('reads the parts the server left out of the total', () => {
    const watch = { subject: { unpriced: [
      { id: 'activity-2', type: 'activity', group: 'activities', label: 'Fado night', reason: 'no_price' },
      { id: 'flight', type: 'flight', group: 'flights', label: 'Flight', reason: 'no_price' },
      { id: 'sim', type: 'other', group: 'other', label: 'SIM / eSIM', reason: 'no_price' },
      null,
    ] } }
    expect(tripUnpriced(watch)).toEqual([
      { kind: 'activity', label: 'Fado night', reason: 'no_price' },
      { kind: 'flight', label: 'Flight', reason: 'no_price' },
      { kind: 'sim', label: 'SIM / eSIM', reason: 'no_price' },
    ])
  })
  it('is empty for a watch made before the server listed them', () => {
    expect(tripUnpriced({ subject: { components: [] } })).toEqual([])
    expect(tripUnpriced(null)).toEqual([])
  })
})

describe('totalDifference', () => {
  const rows = [
    { id: 'flight', type: 'flight', live: true, price: 612 },
    { id: 'activity-0', type: 'activity', live: true, price: 60, unit: 'per person' },
  ]
  const w = { baseline_price: 685, subject: { travellers: 2, ledger: 1, components: rows } }
  it('explains why the watched total differs from My Plan: only live prices can', () => {
    expect(totalDifference(w, 640)).toEqual({
      watched: 685, plan: 640, delta: 45,
      reasons: ['flights are the cheapest live fare on your dates, not the flight you picked', 'activities use their live “from” prices'],
    })
  })
  it('estimates alone never explain a difference: they are counted as My Plan counts them', () => {
    const est = [{ id: 'flight', type: 'flight', live: true, price: 612 }, { id: 'activity-0', type: 'activity', live: false, price: 60 }]
    expect(totalDifference({ baseline_price: 685, subject: { travellers: 2, ledger: 1, components: est } }, 640).reasons)
      .toEqual(['flights are the cheapest live fare on your dates, not the flight you picked'])
  })
  it('says so for a watch started before estimates were counted for the whole party', () => {
    const old = [{ id: 'flight', type: 'flight', live: false, price: 640 }, { id: 'hotel', type: 'hotel', live: true, price: 398 }]
    const d = totalDifference({ baseline_price: 1038, subject: { travellers: 2, components: old } }, 1678)
    expect(d.delta).toBe(-640)
    expect(d.reasons).toEqual([
      'the hotel is its live Google Hotels price',
      'this watch was started before estimates were counted for the whole party',
    ])
    // one traveller: the older estimates were the same
    expect(totalDifference({ baseline_price: 1038, subject: { travellers: 1, components: old } }, 1100).reasons)
      .toEqual(['the hotel is its live Google Hotels price'])
  })
  it('is null when they agree or there is no plan total', () => {
    expect(totalDifference(w, 685.4)).toBeNull()
    expect(totalDifference(w, null)).toBeNull()
  })
})

describe('a multi-city trip watch follows the money ledger', () => {
  // Lisbon then Porto, 4 nights with 1 asked for Lisbon: Porto has 3
  const search = { departure_date: '2026-12-10', return_date: '2026-12-14', num_travelers: 2, destinations: ['Lisbon, Portugal', 'Porto, Portugal'], destination_nights: [1, null] }
  const sel = { flights: [{ price_usd: 100 }, { price_usd: 150 }], hotel: { name: 'Casa do Rio', city: 'Porto', price_per_night_usd: 110, total_price_usd: 440 } }
  const t = (key, opts) => `${key} ${JSON.stringify(opts || {})}`

  it('the hotel part is the ledger\'s line, for its own city\'s nights, and says so', () => {
    const preview = tripPreview(sel, search)
    const hotel = preview.parts.find(p => p.key === 'hotel')
    const line = computeTripCost({ search, selections: sel }).lines.find(l => l.kind === 'hotel')
    // 110 × 3 nights in Porto × 1 room: never × the trip's 4 nights, never the stated 440
    expect(hotel.amount).toBe(330)
    expect(hotel.amount).toBe(line.lo)
    expect(line.params).toMatchObject({ nights: 3, city: 'Porto, Portugal', rooms: 1 })
    expect(costHow(hotel.cost, preview.party, t)).toBe('cost.how.hotelCity {"city":"Porto","nights":3,"rooms":1}')
    expect(preview.total).toBe((100 + 150) * 2 + 330)
    expect(preview.total).toBe(computePlanCost(sel, search))
    // the city with no hotel is named, in no total
    expect(preview.unknown).toEqual([{ kind: 'hotel', label: 'Stay in Lisbon', reason: 'no_hotel', city: 'Lisbon, Portugal', stop: 0 }])
  })

  it('a watched trip names the city without a hotel from the server\'s list', () => {
    const watch = { subject: { unpriced: [
      { id: 'stay-0', type: 'hotel', group: 'stay', label: 'Stay in Lisbon', reason: 'no_hotel', city: 'Lisbon', stop: 0 },
      { id: 'stay-2', type: 'hotel', group: 'stay', label: 'Stay in Rome (stop 3)', reason: 'no_hotel', city: 'Rome', stop: 2, visit: 2 },
      { id: 'hotel', type: 'hotel', group: 'stay', label: 'Namba', reason: 'city_not_in_trip' },
    ] } }
    const unknown = tripUnpriced(watch)
    expect(unknown[0]).toEqual({ kind: 'hotel', label: 'Stay in Lisbon', reason: 'no_hotel', city: 'Lisbon', stop: 0 })
    expect(unknownNames(unknown, t)).toEqual([
      'cost.stayIn {"city":"Lisbon"}', 'cost.stayInStop {"city":"Rome","stop":3}', 'Namba',
    ])
  })
})
