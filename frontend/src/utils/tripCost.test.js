import { describe, expect, it } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'
import { computeTripCost, defaultRooms, fareForParty, hotelStop, planLedger, stayForParty, stopKeys, stopNights, stopVisits, toCents, tripNights, tripStops } from './tripCost'
import { cityCache } from './cityNames'
import { allocateDays } from './mustInclude'

// The same hand-worked cases as the server (backend/tests/test_trip_cost.py)
const FIXTURE = path.resolve(__dirname, '../../../backend/tests/fixtures/trip_cost/cases.json')
const CASES = JSON.parse(fs.readFileSync(FIXTURE, 'utf8')).cases.filter((c) => c.mode === 'plan')

function check(out, expect_) {
  for (const [key, want] of Object.entries(expect_)) {
    if (key === 'total') {
      if (want === null) expect(out.total).toBeNull()
      else {
        expect(out.total).not.toBeNull()
        expect({ lo: out.total.lo, hi: out.total.hi, basis: out.total.basis }).toEqual(want)
        expect(out.total.unit).toBe('USD/trip')
      }
    } else if (['verdict', 'by_estimates', 'limit', 'covers'].includes(key)) expect(out.budget[key]).toEqual(want)
    else if (key === 'budget') expect(out.budget).toBe(want)
    else if (key === 'unknown') {
      // each entry on the keys the case lists (kind, reason, and the city of a stay nobody priced)
      expect(out.unknown.length).toBe(want.length)
      expect(out.unknown.map((u, i) => Object.fromEntries(Object.keys(want[i] || {}).map((k) => [k, u[k] ?? null])))).toEqual(want)
    }
    else if (key === 'assumptions') expect(out.assumptions.map((a) => a.code).sort()).toEqual([...want].sort())
    else if (key === 'notes') expect(out.notes.map((n) => n.code)).toEqual(want)
    else if (key === 'lines') expect(out.lines.map((l) => ({ kind: l.kind, lo: l.lo, hi: l.hi, basis: l.basis }))).toEqual(want)
    else expect(out[key]).toEqual(want)
  }
}

describe('computeTripCost: the shared cases', () => {
  it('has the plan cases', () => expect(CASES.length).toBeGreaterThan(20))
  for (const c of CASES) it(c.name, () => check(computeTripCost(c.req), c.expect))
})

describe('helpers', () => {
  it('never throws on junk', () => {
    for (const req of [null, undefined, [], {}, { search: 'x', selections: { flight: 3, activities: 'no', flights: [null, 4] } },
      { selections: { hotel: { price_per_night_usd: NaN } } }, { search: { num_travelers: true, budget_usd: '3000' }, selections: {} }]) {
      const out = computeTripCost(req)
      expect(out.total === null || out.total.lo >= 0).toBe(true)
    }
  })
  it('one room per two travellers', () => {
    expect([1, 2, 3, 4, 5, 8, 9].map(defaultRooms)).toEqual([1, 1, 2, 2, 3, 4, 5])
    expect(defaultRooms(0)).toBe(1)
    expect(defaultRooms('4')).toBe(1)
  })
  it('rounds cents half up on the number as written', () => {
    expect(toCents(19.995)).toBe(2000)
    expect(toCents(0.1 + 0.2)).toBe(30)
    expect(toCents(1640)).toBe(164000)
    expect(toCents(12.3)).toBe(1230)
  })
  it('nights: whole days, at least one, null without usable dates', () => {
    expect(tripNights({ departure_date: '2027-04-01', return_date: '2027-04-07' })).toBe(6)
    expect(tripNights({ departure_date: '2027-04-01', return_date: '2027-04-01' })).toBe(1)
    expect(tripNights({ departure_date: '2027-04-01' })).toBeNull()
    expect(tripNights({ departure_date: '2027-04-07', return_date: '2027-04-01' })).toBeNull()
    expect(tripNights({ departure_date: '2027-02-31', return_date: '2027-03-05' })).toBeNull()
    expect(tripNights(null)).toBeNull()
  })
  it('a live fare is the party total; an AI fare is per person', () => {
    expect(fareForParty({ price_usd: 1640, live_fare: true }, 2)).toBe(1640)
    expect(fareForParty({ price_usd: 800 }, 2)).toBe(1600)
    expect(fareForParty({ price_usd: 0, live_fare: true }, 2)).toBeNull()
    expect(fareForParty({ price_usd: 'varies' }, 2)).toBeNull()
    expect(fareForParty({ price_usd: 800, live_fare: 'yes' }, 3)).toBe(2400)
  })
  it('a stay is nightly × nights × rooms, else the stated stay × rooms', () => {
    expect(stayForParty({ price_per_night_usd: 140, total_price_usd: 900 }, 6, 2)).toBe(1680)
    expect(stayForParty({ total_price_usd: 900 }, null, 2)).toBe(1800)
    expect(stayForParty({ price_per_night_usd: 140 }, null, 1)).toBeNull()
  })
  it('planLedger reads the budget as the party total and never claims a sure "over"', () => {
    const out = planLedger({ flight: { price_usd: 3200, live_fare: true } }, { num_travelers: 2, budget_usd: 3000 })
    expect(out.budget).toEqual({ limit: 3000, covers: 'party', verdict: 'may_be_over', by_estimates: false })
    expect(out.assumptions.map((a) => a.code)).toEqual([])
  })
})

describe('multi-city stays', () => {
  const trip = (nights, extra = {}) => ({ departure_date: '2027-04-01', return_date: `2027-04-${String(1 + nights).padStart(2, '0')}`, destinations: ['Paris', 'Rome'], ...extra })

  it('splits the trip as the server does: a half goes to the even number', () => {
    // backend allocate_city_days: 5 → [2, 3], 7 → [4, 3], 3 → [2, 1]
    expect(allocateDays(2, 5, null)).toEqual([2, 3])
    expect(allocateDays(2, 7, null)).toEqual([4, 3])
    expect(allocateDays(2, 3, null)).toEqual([2, 1])
    expect(allocateDays(3, 7, null)).toEqual([2, 3, 2])
    expect(allocateDays(4, 6, null)).toEqual([2, 1, 1, 2])
    expect(allocateDays(3, 5, [null, null, 1])).toEqual([2, 2, 1])
    expect(allocateDays(2, 6, [2, null])).toEqual([2, 4])
  })
  it('nights per city: asked nights when they fit, junk is "not asked", null without dates or for one city', () => {
    expect(stopNights(trip(7, { destination_nights: [3, null] }))).toEqual([3, 4])
    expect(stopNights(trip(6, { destination_nights: [9, null] }))).toEqual([3, 3])
    expect(stopNights(trip(6, { destination_nights: [true, '3'] }))).toEqual([3, 3])
    expect(stopNights(trip(6, { destination_nights: 'x' }))).toEqual([3, 3])
    expect(stopNights({ ...trip(6), return_date: null })).toBeNull()
    expect(stopNights({ ...trip(6), destinations: ['Rome'] })).toBeNull()
    expect(tripStops({ destinations: ['Rome'] })).toBeNull()
    expect(tripStops({ destinations: [' Paris ', 4] })).toEqual(['Paris', ''])
  })
  it('a hotel is tied to its city by name, else by the index the server wrote, else not at all', () => {
    const stops = ['Paris, France', 'São Paulo', 'CDG']
    expect(hotelStop({ city: 'paris' }, stops)).toBe(0)
    expect(hotelStop({ city: 'Sao Paulo, Brazil' }, stops)).toBe(1)
    expect(hotelStop({ city: 'Paris', stop_index: 2 }, stops)).toBe(0)
    expect(hotelStop({ city: 'Lyon', stop_index: 2 }, stops)).toBe(2)
    expect(hotelStop({ city: 'Lyon' }, stops)).toBe('city_not_in_trip')
    expect(hotelStop({ city: 'Lyon', stop_index: 3 }, stops)).toBe('city_not_in_trip')
    expect(hotelStop({ stop_index: true }, stops)).toBe('no_city')
    expect(hotelStop({ city: ['Paris'] }, stops)).toBe('no_city')
    expect(hotelStop(null, stops)).toBe('no_city')
  })
  it('the hotel line says which city and how many nights; the missing stay names its city', () => {
    const out = planLedger(
      { hotel: { name: 'Lumen', city: 'Paris', price_per_night_usd: 150 } },
      { ...trip(7, { destination_nights: [3, null] }), num_travelers: 2 },
    )
    expect(out.lines).toEqual([{ kind: 'hotel', label: 'Lumen', lo: 450, hi: 450, basis: 'agent', params: { nightly: 150, nights: 3, rooms: 1, city: 'Paris', stop: 0 } }])
    expect(out.unknown).toEqual([{ kind: 'hotel', label: 'Stay in Rome', reason: 'no_hotel', city: 'Rome', stop: 1 }])
  })
  it('no hotel picked: nothing about stays is listed, as on a one-city trip', () => {
    const out = planLedger({ activities: [{ name: 'A', price_usd: 10 }] }, { ...trip(6), num_travelers: 2 })
    expect(out.unknown).toEqual([])
    expect(out.total.lo).toBe(20)
  })
  it('a city visited twice: the picked hotel is one stay (the first), and each stop knows which visit it is', () => {
    const stops = ['Rome, Italy', 'Florence, Italy', 'Rome, Italy']
    expect(stopVisits(stopKeys(stops))).toEqual([1, null, 2])
    expect(stopVisits(stopKeys(['ORY', 'CDG']))).toEqual([null, null])
    expect(stopVisits(stopKeys(['ORY', 'CDG'], ['Paris', 'Paris, France']))).toEqual([1, 2])
    expect(hotelStop({ city: 'rome' }, stops)).toBe(0)
    const out = planLedger(
      { hotel: { name: 'Sole', city: 'Rome', price_per_night_usd: 100 } },
      { ...trip(7, { destinations: stops, destination_nights: [1, null, null] }), num_travelers: 2 },
    )
    expect(out.lines[0].params).toEqual({ nightly: 100, nights: 1, rooms: 1, city: 'Rome, Italy', stop: 0, visit: 1 })
    expect(out.unknown).toEqual([
      { kind: 'hotel', label: 'Stay in Florence', reason: 'no_hotel', city: 'Florence, Italy', stop: 1 },
      { kind: 'hotel', label: 'Stay in Rome (stop 3)', reason: 'no_hotel', city: 'Rome, Italy', stop: 2, visit: 2 },
    ])
  })
  it('stops held as airport codes are matched through the cities already looked up, never by a lookup of its own', () => {
    const hotel = { name: 'Sole', city: 'Rome', price_per_night_usd: 120 }
    const sd = { ...trip(7, { destinations: ['CDG', 'FCO'] }), num_travelers: 2 }
    cityCache.delete('CDG')
    cityCache.delete('FCO')
    // a plan saved before the server wrote stop_index, and nothing looked up yet: honestly unknown
    expect(planLedger({ hotel }, sd).unknown).toEqual([{ kind: 'hotel', label: 'Sole', reason: 'city_not_in_trip' }])
    cityCache.set('CDG', 'Paris')
    cityCache.set('FCO', 'Rome')
    try {
      const out = planLedger({ hotel }, sd)
      // 7 nights split 4 + 3: 120 × 3 × 1 room
      expect(out.total.lo).toBe(360)
      expect(out.unknown).toEqual([{ kind: 'hotel', label: 'Stay in CDG', reason: 'no_hotel', city: 'CDG', stop: 0 }])
      // the pure ledger takes the names as an argument
      expect(hotelStop(hotel, ['CDG', 'FCO'], ['Paris', 'Rome'])).toBe(1)
      expect(hotelStop(hotel, ['CDG', 'FCO'], [null, 7])).toBe('city_not_in_trip')
      expect(hotelStop(hotel, ['CDG', 'FCO'], 'Rome')).toBe('city_not_in_trip')
    } finally {
      cityCache.delete('CDG')
      cityCache.delete('FCO')
    }
  })
})

// ── Phase 4c: a ground transport selection in the plan ledger ──────────────
describe('transport selection (ground)', () => {
  const topt = (amount, per = 'party', basis = 'estimate', currency = 'USD') => ({
    from: 'London', to: 'Paris', mode: 'train',
    price: { amount, currency, per, basis },
  })
  const tlines = (out) => out.lines.filter((l) => l.kind === 'transport')

  it('counts a party estimate as the trip total (agent)', () => {
    const out = computeTripCost({ search: { num_travelers: 2 }, selections: { transport: [topt(90)] } })
    expect(tlines(out).map((l) => ({ lo: l.lo, basis: l.basis }))).toEqual([{ lo: 90, basis: 'agent' }])
  })
  it('multiplies a per-person price by travellers', () => {
    const out = computeTripCost({ search: { num_travelers: 2 }, selections: { transport: [topt(90, 'person')] } })
    expect(tlines(out)[0].lo).toBe(180)
  })
  it('treats a live price as published', () => {
    const out = computeTripCost({ search: { num_travelers: 1 }, selections: { transport: [topt(90, 'party', 'live')] } })
    expect(tlines(out)[0].basis).toBe('published')
  })
  it('leaves a non-USD price unknown, never converted', () => {
    const out = computeTripCost({ search: { num_travelers: 1 }, selections: { transport: [topt(90, 'party', 'estimate', 'EUR')] } })
    expect(tlines(out)).toEqual([])
    expect(out.unknown.some((u) => u.kind === 'transport')).toBe(true)
  })
})
