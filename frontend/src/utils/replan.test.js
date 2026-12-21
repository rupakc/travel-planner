import { describe, it, expect } from 'vitest'
import { cleanReplanPatch, mergeReplanPatch } from './replan'

describe('replan patches', () => {
  it('keeps only valid C1 keys', () => {
    expect(cleanReplanPatch({
      carbon_target_kg: 580, carbon_targets: { flights: 180, transport: 50, bogus: 1, food: -1, stays: 'x' },
      carbon_appetite: 3, origin: 'XXX', budget_usd: 1,
    })).toEqual({ carbon_target_kg: 580, carbon_targets: { flights: 180, transport: 50 }, carbon_appetite: 1 })
    expect(cleanReplanPatch(null)).toEqual({})
    expect(cleanReplanPatch({ carbon_target_kg: -5, carbon_appetite: NaN, trip_type: 'x' })).toEqual({})
    expect(cleanReplanPatch({ carbon_target_kg: null, carbon_targets: null, optimizations: null }))
      .toEqual({ carbon_target_kg: null, carbon_targets: null, optimizations: null })
    expect(cleanReplanPatch({ trip_type: 'one_way' })).toEqual({ trip_type: 'one_way' })
  })

  it('sanitises optimizations and caps them at 12', () => {
    const many = Array.from({ length: 20 }, (_, i) => ({ id: `f${i}`, title: ` T${i} `, detail: 'do it', category: 'pacing', extra: 1 }))
    const out = cleanReplanPatch({ optimizations: [{ title: '' }, ...many] }).optimizations
    expect(out).toHaveLength(12)
    expect(out[0]).toEqual({ id: 'f0', title: 'T0', detail: 'do it', category: 'pacing' })
    expect(cleanReplanPatch({ optimizations: [{ title: 'x' }] }).optimizations).toEqual([{ id: '', title: 'x', detail: null, category: null }])
  })

  it('merges into the search, keeping earlier re-plan fields', () => {
    const sd = { destination: 'Paris', budget_usd: 3000, optimizations: [{ id: 'a', title: 'A', detail: null, category: null }] }
    const next = mergeReplanPatch(sd, { carbon_target_kg: 500, carbon_appetite: 0.2 })
    expect(next).toEqual({ ...sd, carbon_target_kg: 500, carbon_appetite: 0.2 })
    expect(next).not.toBe(sd)
    expect(sd.carbon_target_kg).toBeUndefined()
  })
})
