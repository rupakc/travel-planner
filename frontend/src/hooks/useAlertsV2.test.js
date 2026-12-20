import { describe, it, expect } from 'vitest'
import { alertsV2State } from './useAlertsV2'

const f = (features) => ({ features })

describe('alertsV2State (legacy feature flags)', () => {
  it('is on by config', () => {
    expect(alertsV2State(f({ alerts_api: 2, price_alerts_v2: true, live_prices: true }), null))
      .toMatchObject({ on: true, livePrices: true, canCreate: true, source: 'config' })
  })

  it('reports no live prices without a key but stays on (read/manage still work)', () => {
    expect(alertsV2State(f({ alerts_api: 2, price_alerts_v2: true, live_prices: false }), null))
      .toMatchObject({ on: true, livePrices: false, canCreate: false })
  })

  it('is on by override only when alerts_api is 2', () => {
    expect(alertsV2State(f({ alerts_api: 2 }), '1')).toMatchObject({ on: true, source: 'override' })
    expect(alertsV2State(f({ alerts_api: 1 }), '1').on).toBe(false)
    expect(alertsV2State(f({ alerts_api: true }), '1').on).toBe(false)
  })

  it('is off on an old backend whatever is stored', () => {
    expect(alertsV2State(f({ price_alerts_v2: true }), '1'))
      .toMatchObject({ on: false, livePrices: false, canCreate: false, source: 'off' })
    expect(alertsV2State({}, '1').on).toBe(false)
    expect(alertsV2State(undefined, '1').on).toBe(false)
  })

  it('tp_alerts2=0 turns it off even when the server enables it', () => {
    expect(alertsV2State(f({ alerts_api: 2, price_alerts_v2: true }), '0').on).toBe(false)
  })

  it('is off without the flag or override', () => {
    expect(alertsV2State(f({ alerts_api: 2 }), null).on).toBe(false)
  })

  it('defaults to all four kinds', () => {
    expect(alertsV2State(f({ alerts_api: 2, price_alerts_v2: true, live_prices: true }), null).kinds)
      .toEqual(['flight', 'hotel', 'activity', 'trip'])
  })
})

describe('alertsV2State (config.alerts discovery block)', () => {
  const withBlock = (alerts, features = {}) => ({ features, alerts })

  it('prefers the dedicated alerts block over the legacy flags', () => {
    // Block says on + live, legacy flags say off: the block wins.
    const config = withBlock(
      { api: 2, price_alerts_v2: true, live_prices: true, kinds: ['flight', 'hotel', 'activity', 'trip'], create_requires_live_prices: true },
      { alerts_api: 1, price_alerts_v2: false, live_prices: false },
    )
    expect(alertsV2State(config, null)).toMatchObject({ on: true, livePrices: true, canCreate: true, source: 'config' })
  })

  it('shows the full experience but blocks create when the block has no live prices', () => {
    const config = withBlock({ api: 2, price_alerts_v2: true, live_prices: false, create_requires_live_prices: true })
    expect(alertsV2State(config, null)).toMatchObject({ on: true, livePrices: false, canCreate: false })
  })

  it('allows create without a key when create_requires_live_prices is false', () => {
    const config = withBlock({ api: 2, price_alerts_v2: true, live_prices: false, create_requires_live_prices: false })
    expect(alertsV2State(config, null)).toMatchObject({ on: true, livePrices: false, canCreate: true })
  })

  it('carries the server-advertised kinds', () => {
    const config = withBlock({ api: 2, price_alerts_v2: true, live_prices: true, kinds: ['flight', 'hotel'] })
    expect(alertsV2State(config, null).kinds).toEqual(['flight', 'hotel'])
  })

  it('honours the browser override against the block too', () => {
    expect(alertsV2State(withBlock({ api: 2, price_alerts_v2: false }), '1')).toMatchObject({ on: true, source: 'override' })
    expect(alertsV2State(withBlock({ api: 2, price_alerts_v2: true }), '0').on).toBe(false)
  })

  it('an old backend (no block, no api) stays classic', () => {
    expect(alertsV2State({ features: { price_alerts_v2: true } }, '1').on).toBe(false)
  })
})
