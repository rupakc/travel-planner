import { describe, it, expect } from 'vitest'
import {
  plannerCategories, targetsFor, positionsForTotal, positionFor, appetiteFor, appetiteBand, replanPatch, sumOf,
} from './carbonPlanner'

const DATA = {
  categories: [
    { key: 'flights', kg: 600 }, { key: 'stays', kg: 250 }, { key: 'ground', kg: 50 },
    { key: 'food', kg: 100 }, { key: 'activities', kg: 0 },
  ],
}

describe('carbonPlanner', () => {
  it('keeps categories with emissions in a fixed order, maps ground → transport, falls back to 30 % floors', () => {
    const cats = plannerCategories(DATA)
    expect(cats.map((c) => [c.key, c.targetKey, c.current, c.min, c.hinted])).toEqual([
      ['flights', 'flights', 600, 180, false], ['stays', 'stays', 250, 75, false],
      ['ground', 'transport', 50, 15, false], ['food', 'food', 100, 30, false],
    ])
  })

  it('uses targets_hint floors, target keys, levers and notes when present', () => {
    const cats = plannerCategories({ ...DATA, targets_hint: { current_kg: 1000, floor_kg: 500, method: 'estimate', categories: [
      { key: 'flights', target_key: 'flights', current_kg: 600, floor_kg: 420, levers: [
        { code: 'economy', label: 'Fly economy', kg_after: 420, saving_kg: 180, params: {} }, { label: '' }, 'junk'] },
      { key: 'ground', target_key: 'transport', current_kg: 50, floor_kg: 5 },
      { key: 'stays', target_key: 'stays', current_kg: 250, floor_kg: 999, note_code: 'hotel_country_average' },
      { key: 'food', floor_kg: 'junk' },
    ] } })
    const by = Object.fromEntries(cats.map((c) => [c.key, c]))
    expect(by.flights.min).toBe(420)
    expect(by.flights.levers).toEqual([{ code: 'economy', label: 'Fly economy', kg_after: 420, saving_kg: 180, params: {} }])
    expect(by.ground).toMatchObject({ min: 5, targetKey: 'transport' })
    expect(by.stays).toMatchObject({ min: 250, noteCode: 'hotel_country_average' })
    expect(by.food).toMatchObject({ min: 30, hinted: false, levers: [], noteCode: null })
  })

  it('handles a missing or malformed answer', () => {
    expect(plannerCategories(null)).toEqual([])
    expect(plannerCategories({ categories: 'x' })).toEqual([])
  })

  it('targets default to current; the total slider scales every category inside its range', () => {
    const cats = plannerCategories(DATA)
    expect(Object.values(targetsFor(cats, {})).reduce((a, b) => a + b)).toBe(1000)
    const pos = positionsForTotal(cats, {}, 650) // floor 300, current 1000 → half way
    const t = targetsFor(cats, pos)
    expect(Math.round(Object.values(t).reduce((a, b) => a + b))).toBe(650)
    expect(t.flights).toBeCloseTo(390)
    // keeps the shape of an earlier per-category choice when the total moves
    const flightsLow = { flights: 0 }
    const p2 = positionsForTotal(cats, flightsLow, 440) // below today's 580
    expect(p2.flights).toBe(0)
    expect(Math.round(Object.values(targetsFor(cats, p2)).reduce((a, b) => a + b))).toBe(440)
    // going up from 580 to 790: every gap below current halves
    const p3 = positionsForTotal(cats, flightsLow, (580 + sumOf(cats, 'current')) / 2)
    expect(targetsFor(cats, p3).flights).toBeCloseTo(390)
    expect(targetsFor(cats, p3).stays).toBe(250)
    // going up again shrinks gaps proportionally, reaching current at the top
    const top = positionsForTotal(cats, p2, 5000)
    expect(Object.values(top).every((p) => p === 1)).toBe(true)
    const bottom = positionsForTotal(cats, {}, 0)
    expect(Object.values(bottom).every((p) => p === 0)).toBe(true)
  })

  it('positionFor clamps and survives a zero-width range', () => {
    expect(positionFor({ min: 10, current: 20 }, 15)).toBe(0.5)
    expect(positionFor({ min: 10, current: 20 }, 99)).toBe(1)
    expect(positionFor({ min: 20, current: 20 }, 20)).toBe(1)
  })

  it('appetite = clamp(1 − cut/0.45, 0, 1), suggested wins, never above the current appetite (0.5 default)', () => {
    expect(appetiteFor(0)).toBe(0.5)
    expect(appetiteFor(0, { base: 0.8 })).toBe(0.8)
    expect(appetiteFor(0.09, { base: 1 })).toBe(0.8)
    expect(appetiteFor(0.225)).toBe(0.5)
    expect(appetiteFor(0.3)).toBe(0.33)
    expect(appetiteFor(0.45)).toBe(0)
    expect(appetiteFor(0.9)).toBe(0)
    expect(appetiteFor(0.1, { suggested: 0.2 })).toBe(0.2)
    expect(appetiteFor(0.1, { suggested: 0.9 })).toBe(0.5)
    expect(appetiteFor(0.3, { suggested: 7 })).toBe(0.33)
    expect(appetiteFor(0.3, { base: 0.2 })).toBe(0.2)
    expect(appetiteBand(0.1)).toBe('low')
    expect(appetiteBand(0.5)).toBe('balanced')
    expect(appetiteBand(0.8)).toBe('flexible')
  })

  it('builds the C1 re-plan patch', () => {
    const cats = plannerCategories(DATA)
    const patch = replanPatch(cats, { flights: 0 })
    expect(patch).toEqual({
      carbon_target_kg: 580,
      carbon_targets: { flights: 180, stays: 250, transport: 50, food: 100 },
      carbon_appetite: 0.07,
    })
  })
})
