import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { leverName, targetCheckSentences } from './carbonTargetCheck'
import { replanTargets, carbonRequestFromResults } from './carbon'

const t = i18n.getFixedT('en', 'results')
const st = (state, target, actual, over = 0) => ({ target_kg: target, actual_kg: actual, over_kg: over, state, met: state === 'met' })
const base = (over = {}) => ({ total: null, categories: [], not_higher: null, weakest_method: 'estimate', flight_methods: ['factor'], left_out: [], floor_kg: 106, reachable: true, levers: [], ...over })

describe('targetCheckSentences', () => {
  it('nothing without a check or without a target', () => {
    expect(targetCheckSentences(null, t)).toEqual([])
    expect(targetCheckSentences(base(), t)).toEqual([])
    expect(targetCheckSentences(base({ left_out: ['flights_none'] }), t)).toEqual([])
  })
  it('met is said as "by our estimates"', () => {
    const [s] = targetCheckSentences(base({ total: st('met', 500, 476.4) }), t)
    expect(s.tone).toBe('ok')
    expect(s.text).toBe('Your target was 500 kg. This plan comes to 476 kg: target met, by our estimates.')
  })
  it('missed gives the overshoot and the smallest change', () => {
    const lines = targetCheckSentences(base({
      total: st('missed', 420, 476.4, 56.4),
      levers: [{ category: 'food', code: 'diet', label: 'Eat vegan', saving_kg: 61.1, params: { diet: 'vegan' } }],
    }), t)
    expect(lines.map((l) => l.key)).toEqual(['total', 'levers'])
    expect(lines[0].text).toContain('56 kg over')
    expect(lines[1].text).toBe('The smallest change that would reach it: Meals: Vegan (−61 kg).')
  })
  it('a category miss names the category', () => {
    const lines = targetCheckSentences(base({
      total: st('met', 500, 470),
      categories: [{ key: 'food', target_key: 'food', ...st('missed', 60, 101.2, 41.2) }, { key: 'ground', target_key: 'transport', ...st('met', 20, 9.5) }],
      levers: [{ category: 'food', code: 'diet', label: 'Eat vegan', saving_kg: 61.1, params: { diet: 'vegan' } }],
    }), t)
    expect(lines.map((l) => l.key)).toEqual(['total', 'cat-food', 'levers'])
    expect(lines[1].text).toBe('Food: 101 kg, 41 kg over its 60 kg target.')
  })
  it('an unreachable target says so, with the lowest measurable figure', () => {
    const lines = targetCheckSentences(base({ total: st('missed', 50, 476.4, 426.4), reachable: false, levers: null }), t)
    expect(lines.map((l) => l.key)).toEqual(['total', 'unreachable'])
    expect(lines[1].text).toContain('about 106 kg')
  })
  it('cannot tell, parts left out and mixed flight methods are each one sentence', () => {
    const lines = targetCheckSentences(base({ total: st('cannot_tell', 400, 0), left_out: ['flights_none'], flight_methods: ['factor', 'measured_tim'] }), t)
    expect(lines.map((l) => l.key)).toEqual(['total', 'left-out', 'mixed'])
    expect(lines[0].tone).toBe('note')
  })
  it('never shows "0 kg over" for a miss under half a kilogram', () => {
    expect(targetCheckSentences(base({ total: st('missed', 420, 420.6, 0.6) }), t)[0].text).toContain('1 kg over')
  })
})

describe('leverName', () => {
  it('translates known codes, joins a floor, falls back to the label', () => {
    expect(leverName({ code: 'nonstop', label: 'Fly non-stop' }, t)).toBe('Fly non-stop')
    expect(leverName({ code: 'diet', label: 'Eat vegetarian', params: { diet: 'vegetarian' } }, t)).toBe('Meals: Vegetarian')
    expect(leverName({ code: 'diet', label: 'Eat less' }, t)).toBe('Eat less')
    expect(leverName({ code: 'all', label: 'x', levers: [{ code: 'walk_cycle' }, { code: 'intercity_rail' }] }, t)).toBe('Walk or cycle + Go between cities by train')
    expect(leverName({ code: 'new_thing', label: 'New thing' }, t)).toBe('New thing')
    expect(leverName(null, t)).toBe('')
  })
})

describe('replanTargets', () => {
  it('sends the re-plan targets, and nothing for an ordinary search', () => {
    expect(replanTargets({})).toEqual({})
    expect(replanTargets({ carbon_target_kg: 420, carbon_targets: { food: 60, transport: 12.5, bogus: 3, stays: -1, flights: 'x' } }))
      .toEqual({ target_kg: 420, targets: { food: 60, transport: 12.5 } })
    expect(replanTargets({ carbon_target_kg: NaN, carbon_targets: [] })).toEqual({})
  })
  it('rides on the results request only when present', () => {
    const plain = carbonRequestFromResults({ searchData: { origin: 'LHR' }, results: {}, diet: 'mixed' })
    expect('target_kg' in plain || 'targets' in plain).toBe(false)
    const replanned = carbonRequestFromResults({ searchData: { origin: 'LHR', carbon_target_kg: 300 }, results: {}, diet: 'mixed' })
    expect(replanned.target_kg).toBe(300)
  })
})
