// @vitest-environment node
import { describe, it, expect } from 'vitest'
import { computePlanTrust } from './planTrust'

const verified = (extra = {}) => ({
  verification: { status: 'verified', verifiers: [{ id: 'link', status: 'pass' }, { id: 'web_search', status: 'pass' }] },
  ...extra,
})
const unverified = (extra = {}) => ({ verification: { status: 'unverified' }, ...extra })

describe('computePlanTrust — empty / absent', () => {
  it('returns all zeros and no official facts for empty selections', () => {
    const t = computePlanTrust({})
    expect(t).toEqual({
      total: 0,
      confirmed: 0,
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
    // One named source is not independent confirmation; it has its own line
    expect(t.confirmed).toBe(0)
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

  it('counts a link_verified hotel as found online, never as confirmed', () => {
    const t = computePlanTrust({ hotel: { link_verified: true } })
    expect(t.total).toBe(1)
    expect(t.confirmed).toBe(0)
    expect(t.foundOnline).toBe(1)
    expect(t.estimatedPrices).toBe(1)
  })
})

describe('computePlanTrust — link_verified places', () => {
  it('counts as found online but not confirmed, and no estimated price', () => {
    const t = computePlanTrust({ places_to_see: [{ link_verified: true }] })
    expect(t.total).toBe(1)
    expect(t.confirmed).toBe(0)
    expect(t.foundOnline).toBe(1)
    // Places show no price.
    expect(t.estimatedPrices).toBe(0)
  })

  it('does not double-count a verified item that is also link_verified', () => {
    const t = computePlanTrust({ activities: [verified({ link_verified: true })] })
    expect(t.confirmed).toBe(1)
    expect(t.foundOnline).toBe(0)
  })
})

describe('computePlanTrust — trips saved under the old rules', () => {
  it('re-judges a stored "verified" from its evidence', () => {
    const old = { verification: { status: 'verified', verifiers: [{ id: 'web_search', status: 'pass' }, { id: 'ai_crosscheck', status: 'pass' }] } }
    expect(computePlanTrust({ activities: [old] }).confirmed).toBe(0)
  })

  it('does not count a contradicted item as found online', () => {
    const t = computePlanTrust({ places_to_see: [{ link_verified: true, verification: { status: 'conflict' } }] })
    expect(t.foundOnline).toBe(0)
  })
})

describe('computePlanTrust — officialFacts from sections', () => {
  it('reads visa/emergency_card/forex authority', () => {
    const official = { verification: { authority: 'official', rules: 2 } }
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
    expect(t.confirmed).toBe(0)
    expect(t.live).toBe(0)
    expect(t.foundOnline).toBe(0)
    // Two activities (estimated) + no event price.
    expect(t.estimatedPrices).toBe(2)
    expect(t.officialFacts).toEqual({ visa: false, emergency: false, forex: false })
  })
})

// ── Phase 4c: a ground transport selection ─────────────────────────────────
describe('transport selection trust', () => {
  const topt = (basis) => ({ from: 'London', to: 'Paris', mode: 'train', price: { amount: 90, currency: 'USD', per: 'party', basis } })

  it('counts a live-priced transport item as live, toward total', () => {
    const t = computePlanTrust({ transport: [topt('live')] })
    expect(t.total).toBe(1)
    expect(t.live).toBe(1)
    expect(t.estimatedPrices).toBe(0)
    expect(t.confirmed).toBe(0)
  })

  it('counts an estimated transport item as an estimated price', () => {
    const t = computePlanTrust({ transport: [topt('estimate')] })
    expect(t.total).toBe(1)
    expect(t.estimatedPrices).toBe(1)
    expect(t.live).toBe(0)
    expect(t.confirmed).toBe(0)
  })
})
