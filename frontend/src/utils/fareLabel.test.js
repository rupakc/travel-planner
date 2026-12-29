import { describe, expect, it } from 'vitest'
import { fareUnitLabel, faresForParty, partyUnitLabel, travellersOf } from './fareLabel'

const live = { price_usd: 1640, live_fare: true }
const ai = { price_usd: 800 }

describe('fareUnitLabel', () => {
  it('a live fare of a party is a total, never "per person"', () => {
    expect(fareUnitLabel(live, 2)).toBe('total for 2 travellers')
    expect(fareUnitLabel(live, 2, { roundTrip: true })).toBe('round-trip, total for 2 travellers')
  })
  it('an AI-written fare is per person', () => {
    expect(fareUnitLabel(ai, 2)).toBe('per person')
    expect(fareUnitLabel(ai, 2, { roundTrip: true })).toBe('round-trip / person')
  })
  it('for one traveller both are the same thing', () => {
    expect(fareUnitLabel(live, 1)).toBe('per person')
    expect(fareUnitLabel(live, undefined)).toBe('per person')
  })
})

describe('party sums', () => {
  it('adds each fare in its own unit', () => {
    expect(faresForParty([live, ai, { price_usd: 'varies' }], 2)).toBe(1640 + 1600)
    expect(faresForParty(null, 2)).toBe(0)
  })
  it('labels a party total only when there is a party', () => {
    expect(partyUnitLabel(3)).toBe('for 3 travellers')
    expect(partyUnitLabel(1)).toBe('')
  })
  it('reads the travellers from the search', () => {
    expect(travellersOf({ num_travelers: 4 })).toBe(4)
    expect(travellersOf(null)).toBe(1)
  })
})
