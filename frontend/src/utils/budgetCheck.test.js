import { describe, expect, it } from 'vitest'
import { budgetCheckSentence, localizeEngineFinding, unknownPartNames } from './budgetCheck'

const check = (over = {}) => ({ verdict: 'within', limit: 3000, covers: 'party', by_estimates: true, lo: 2500, hi: 2900, basis: 'agent', unknown: 0, travellers: 2, rooms: 1, ...over })

describe('budgetCheckSentence', () => {
  it('within: a range, the budget, and that these are estimates', () => {
    const s = budgetCheckSentence(check())
    expect(s).toContain('$2,500–$2,900')
    expect(s).toContain('$3,000')
    expect(s).toMatch(/estimates/)
  })
  it('one figure when low and high agree', () => {
    expect(budgetCheckSentence(check({ hi: 2500 }))).toContain('about $2,500 for the whole party')
  })
  it('depends on the options picked', () => {
    expect(budgetCheckSentence(check({ verdict: 'depends', hi: 3700 }))).toMatch(/depending on the flight and hotel/)
  })
  it('may be over speaks of the cheapest options only', () => {
    const s = budgetCheckSentence(check({ verdict: 'may_be_over', lo: 4000, hi: 6000 }))
    expect(s).toContain('even the cheapest options come to about $4,000')
    expect(s).not.toContain('6,000')
    expect(s).toMatch(/estimates/)
  })
  it('over names live fares and never says "estimates"', () => {
    const s = budgetCheckSentence(check({ verdict: 'over', lo: 3400, hi: 3400, by_estimates: false }))
    expect(s).toMatch(/live fares/)
    expect(s).not.toMatch(/estimates/)
  })
  it('cannot tell needs no figures', () => {
    expect(budgetCheckSentence(check({ verdict: 'cannot_tell', lo: null, hi: null, unknown: 1 }))).toMatch(/cannot tell/)
  })
  it('cannot tell names the part that has no price when the server says which', () => {
    const one = check({ verdict: 'cannot_tell', lo: 900, hi: 1200, unknown: 1, unknown_parts: [{ kind: 'hotel', reason: 'no_hotel', city: 'Rome, Italy' }] })
    expect(budgetCheckSentence(one)).toBe('Budget check: we cannot tell whether this fits your $3,000 budget, because this part of the trip has no price: the stay in Rome.')
    const many = check({ verdict: 'cannot_tell', lo: null, hi: null, unknown: 4, unknown_parts: [
      { kind: 'flight', reason: 'no_results' }, { kind: 'hotel', reason: 'no_price' },
      { kind: 'hotel', reason: 'no_dates', city: 'Paris' }, { kind: 'itinerary', reason: 'no_price' }, { kind: 'flight', reason: 'unpriced_option' },
    ] })
    expect(budgetCheckSentence(many)).toBe('Budget check: we cannot tell whether this fits your $3,000 budget, because these parts of the trip have no price: the flights, the hotel, the stay in Paris, activities and meals.')
  })
  it('two stays in one city are told apart by their stop', () => {
    const twice = check({ verdict: 'cannot_tell', lo: 240, hi: 240, unknown: 2, unknown_parts: [
      { kind: 'hotel', reason: 'no_hotel', city: 'Rome, Italy', stop: 0, visit: 1 },
      { kind: 'hotel', reason: 'no_hotel', city: 'Rome, Italy', stop: 2, visit: 2 },
    ] })
    expect(unknownPartNames(twice)).toEqual(['the stay in Rome (stop 1 of the trip)', 'the stay in Rome (stop 3 of the trip)'])
    // a city visited once carries a stop too, and is named plainly
    expect(unknownPartNames({ unknown_parts: [{ kind: 'hotel', reason: 'no_hotel', city: 'Kyoto', stop: 1 }] })).toEqual(['the stay in Kyoto'])
  })
  it('an older server, or a part we cannot name, gets the general sentence', () => {
    const general = 'Budget check: we cannot tell whether this fits your $3,000 budget, because part of the trip has no price.'
    expect(budgetCheckSentence(check({ verdict: 'cannot_tell', lo: null, hi: null, unknown: 1 }))).toBe(general)
    expect(budgetCheckSentence(check({ verdict: 'cannot_tell', lo: null, hi: null, unknown_parts: [{ kind: 'spaceship' }, { kind: 'hotel' }] }))).toBe(general)
    for (const bad of [null, {}, { unknown_parts: 'x' }, { unknown_parts: [null] }]) expect(unknownPartNames(bad)).toEqual([])
    // a verdict that can be told never lists parts
    expect(budgetCheckSentence(check({ unknown_parts: [{ kind: 'hotel' }] }))).toMatch(/within your/)
  })
  it('says nothing on anything it does not understand', () => {
    for (const bad of [null, undefined, 'x', {}, check({ verdict: 'great' }), check({ limit: '3000' }), check({ lo: null })]) {
      expect(budgetCheckSentence(bad)).toBeNull()
    }
  })
})

describe('localizeEngineFinding', () => {
  const engine = { id: 'budget-over-budget-ledger', origin: 'engine', code: 'over_budget', certainty: 'may_clash', severity: 'medium', title: 'x', detail: 'y', params: { total: 4000, limit: 3000 } }
  it('writes the title and detail from the code and figures', () => {
    const f = localizeEngineFinding(engine)
    expect(f.title).toBe('The trip may cost more than your budget')
    expect(f.detail).toContain('$4,000')
    expect(f.detail).toContain('$3,000')
    expect(f.issue).toBe(f.detail)
    expect(localizeEngineFinding({ ...engine, certainty: 'clashes' }).title).toBe('The trip costs more than your budget')
  })
  it('leaves agent findings, unknown codes and broken params alone', () => {
    const agent = { ...engine, origin: 'agent' }
    expect(localizeEngineFinding(agent)).toBe(agent)
    const other = { ...engine, code: 'new_rule' }
    expect(localizeEngineFinding(other)).toBe(other)
    const broken = { ...engine, params: {} }
    expect(localizeEngineFinding(broken)).toBe(broken)
    expect(localizeEngineFinding(null)).toBeNull()
  })
})
