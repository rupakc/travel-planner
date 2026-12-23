// @vitest-environment node
import { describe, it, expect } from 'vitest'
import { isItemVerified, isSectionOfficial, isSectionVerified } from './evidence'

const pass = (id, ...sites) => ({ id, status: 'pass', ...(sites.length ? { sites } : {}) })
const item = (...verifiers) => ({ status: 'verified', verifiers })

describe('isItemVerified', () => {
  it.each([
    ['its own page + another website', [pass('link', 'a.jp'), pass('web_search', 'b.org')], true],
    ['two websites from one search', [pass('web_search', 'a.jp', 'b.org')], true],
    ['the same website twice', [pass('link', 'a.jp'), pass('web_search', 'a.jp')], false],
    ['one website', [pass('web_search', 'a.jp')], false],
    // saved before websites were counted
    ['old: own page + web search', [pass('link'), pass('web_search')], true],
    ['old: web search + the AI that read it', [pass('web_search'), pass('ai_crosscheck')], false],
    ['old: live fare + web search', [pass('reference'), pass('web_search')], false],
    ['old: failed checks do not count', [pass('link'), { id: 'web_search', status: 'fail' }], false],
    ['no evidence at all', [], false],
  ])('%s', (_name, verifiers, expected) => {
    expect(isItemVerified(item(...verifiers))).toBe(expected)
  })

  it('needs the backend to say so too, and is safe on bad input', () => {
    const two = [pass('link', 'a.jp'), pass('web_search', 'b.org')]
    expect(isItemVerified({ status: 'partial', verifiers: two })).toBe(false)
    expect(isItemVerified({ status: 'verified', pending: true, verifiers: two })).toBe(false)
    for (const bad of [null, undefined, 'x', [], {}, { status: 'verified' }, { status: 'verified', verifiers: 'x' }, item(null, 3, 'x')]) {
      expect(isItemVerified(bad)).toBe(false)
    }
  })
})

describe('sections', () => {
  it('trusts only results judged by the current rules', () => {
    expect(isSectionVerified({ level: 'verified', rules: 2 })).toBe(true)
    expect(isSectionVerified({ level: 'verified', confidence: 1 })).toBe(false)
    expect(isSectionVerified({ level: 'partial', rules: 2 })).toBe(false)
    expect(isSectionOfficial({ level: 'verified', authority: 'official', rules: 2 })).toBe(true)
    expect(isSectionOfficial({ level: 'verified', authority: 'official' })).toBe(false)
    expect(isSectionOfficial(null)).toBe(false)
  })
})
