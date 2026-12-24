import { describe, expect, it } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'
import { computeTripCost, defaultRooms, fareForParty, planLedger, stayForParty, toCents, tripNights } from './tripCost'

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
    else if (key === 'unknown') expect(out.unknown.map((u) => ({ kind: u.kind, reason: u.reason }))).toEqual(want)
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
