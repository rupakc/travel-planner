import { describe, expect, it } from 'vitest'
import { budgetCheckSentence, localizeEngineFinding } from './budgetCheck'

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
