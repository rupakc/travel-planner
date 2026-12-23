// @vitest-environment node
import { describe, it, expect } from 'vitest'
import { computePlanTrust } from './planTrust'

const verified = (extra = {}) => ({ verification: { status: 'verified' }, ...extra })
const unverified = (extra = {}) => ({ verification: { status: 'unverified' }, ...extra })

describe('computePlanTrust — empty / absent', () => {
  it('returns all zeros and no official facts for empty selections', () => {
    const t = computePlanTrust({})
    expect(t).toEqual({
      total: 0,
      confirmed: 0,
      verified: 0,
      official: 0,
      live: 0,
      foundOnline: 0,
      estimatedPrices: 0,
      officialFacts: { visa: false, emergency: false, forex: false },
    })
  })

  it('tolerates null / undefined selections', () => {
    expect(computePlanTrust(null).total).toBe(0)
    expect(computePlanTrust(undefined).total).toBe(0)
    expect(computePlanTrust(null).officialFacts).toEqual({ visa: false, emergency: false, forex: false })
  })
})

describe('computePlanTrust — activities', () => {
  it('counts a verified activity and an unverified activity', () => {
    const t = computePlanTrust({ activities: [verified(), unverified()] })
    expect(t.total).toBe(2)
    expect(t.verified).toBe(1)
    expect(t.confirmed).toBe(1)
    expect(t.foundOnline).toBe(0)
    // Both activities carry an AI-estimated price.
    expect(t.estimatedPrices).toBe(2)
  })
})

describe('computePlanTrust — flights', () => {
  it('distinguishes a live fare from an estimated one', () => {
    const t = computePlanTrust({
      flights: [{ live_fare: true }, { price_usd: 500 }],
    })
    expect(t.total).toBe(2)
    expect(t.live).toBe(1)
    // The live-fare flight is a positive signal even without a verification block.
    expect(t.confirmed).toBe(1)
    expect(t.verified).toBe(0)
    // Only the non-live flight has an estimated price.
    expect(t.estimatedPrices).toBe(1)
  })

  it('does not treat a hotel/activity live_fare flag as a live fare', () => {
    // live_fare is flights-only; a stray flag elsewhere must not count as live.
    const t = computePlanTrust({ activities: [{ live_fare: true }] })
    expect(t.live).toBe(0)
    expect(t.confirmed).toBe(0)
    expect(t.estimatedPrices).toBe(1)
  })
})

describe('computePlanTrust — hotel', () => {
  it('counts a present hotel toward total and estimatedPrices', () => {
    const t = computePlanTrust({ hotel: { name: 'Grand' } })
    expect(t.total).toBe(1)
    expect(t.estimatedPrices).toBe(1)
    expect(t.confirmed).toBe(0)
  })

  it('counts a link_verified hotel as confirmed/foundOnline', () => {
    const t = computePlanTrust({ hotel: { link_verified: true } })
    expect(t.total).toBe(1)
    expect(t.confirmed).toBe(1)
    expect(t.foundOnline).toBe(1)
    expect(t.verified).toBe(0)
    expect(t.estimatedPrices).toBe(1)
  })
})

describe('computePlanTrust — link_verified places', () => {
  it('counts as confirmed/foundOnline but not verified, and no estimated price', () => {
    const t = computePlanTrust({ places_to_see: [{ link_verified: true }] })
    expect(t.total).toBe(1)
    expect(t.confirmed).toBe(1)
    expect(t.foundOnline).toBe(1)
    expect(t.verified).toBe(0)
    // Places show no price.
    expect(t.estimatedPrices).toBe(0)
  })

  it('does not double-count a verified item that is also link_verified', () => {
    const t = computePlanTrust({ activities: [verified({ link_verified: true })] })
    expect(t.verified).toBe(1)
    expect(t.confirmed).toBe(1)
    expect(t.foundOnline).toBe(0)
  })
})

describe('computePlanTrust — official authority', () => {
  it('increments official for an item with authority: official', () => {
    const t = computePlanTrust({
      events: [{ verification: { status: 'verified', authority: 'official' } }],
    })
    expect(t.official).toBe(1)
    expect(t.verified).toBe(1)
    expect(t.confirmed).toBe(1)
    // Events show no price.
    expect(t.estimatedPrices).toBe(0)
  })
})

describe('computePlanTrust — officialFacts from sections', () => {
  it('reads visa/emergency_card/forex authority', () => {
    const official = { verification: { authority: 'official' } }
    const sections = {
      visa: official,
      emergency_card: { verification: { authority: null } },
      forex: official,
    }
    const t = computePlanTrust({}, sections)
    expect(t.officialFacts).toEqual({ visa: true, emergency: false, forex: true })
  })

  it('treats a missing or malformed sections as no official facts', () => {
    expect(computePlanTrust({}, null).officialFacts).toEqual({ visa: false, emergency: false, forex: false })
    expect(computePlanTrust({}, 'nope').officialFacts).toEqual({ visa: false, emergency: false, forex: false })
    expect(computePlanTrust({}, { visa: {} }).officialFacts.visa).toBe(false)
  })
})

describe('computePlanTrust — malformed inputs do not throw', () => {
  it('handles null buckets, null items, and non-object verification', () => {
    const selections = {
      flights: null,
      hotel: 'not-an-object',
      activities: [null, undefined, { verification: 'bad' }, { verification: null }],
      places_to_see: 'nope',
      events: [{}],
    }
    let t
    expect(() => {
      t = computePlanTrust(selections, { forex: 'bad', visa: 42 })
    }).not.toThrow()
    // null/undefined items are dropped; the two object activities + the one event count.
    expect(t.total).toBe(3)
    expect(t.verified).toBe(0)
    expect(t.confirmed).toBe(0)
    expect(t.official).toBe(0)
    expect(t.live).toBe(0)
    expect(t.foundOnline).toBe(0)
    // Two activities (estimated) + no event price.
    expect(t.estimatedPrices).toBe(2)
    expect(t.officialFacts).toEqual({ visa: false, emergency: false, forex: false })
  })
})
