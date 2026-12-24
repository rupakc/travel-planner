import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { savedSpendingStyle, spendingStyleHint, spendingStylePayload } from './spendingStyle'

describe('saved spending style', () => {
  it('is only a known style', () => {
    expect(savedSpendingStyle({ budget_category: 'high' })).toBe('high')
    expect(savedSpendingStyle({ budget_category: 'medium' })).toBe('medium')
    for (const bad of [null, undefined, {}, { budget_category: 3000 }, { budget_category: 'weird' }, { budget_category: '' }]) {
      expect(savedSpendingStyle(bad)).toBeNull()
    }
  })

  it('is synced back unchanged, or left out', () => {
    expect(spendingStylePayload({ budget_category: 'low' })).toEqual({ budget_category: 'low' })
    expect(spendingStylePayload({ budget_category: 'medium' })).toEqual({ budget_category: 'medium' })
    // unknown (preferences not loaded): send nothing, the backend keeps its own
    expect(spendingStylePayload(null)).toEqual({})
    // a backend that keeps the stored style gets nothing: this copy may be stale
    expect(spendingStylePayload({ budget_category: 'low' }, { backendKeeps: true })).toEqual({})
    expect(spendingStylePayload({ budget_category: 'x' })).toEqual({})
  })

  it('is a hint only without a budget, only low or high, only when the backend does it', () => {
    const on = { enabled: true }
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'high' }, budget: '' })).toBe('high')
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'low' }, budget: null })).toBe('low')
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'low' }, budget: '0' })).toBe('low')
    // a typed budget is the wish
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'high' }, budget: '2500' })).toBeNull()
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'high' }, budget: 2500 })).toBeNull()
    // medium is also "never chose"
    expect(spendingStyleHint({ ...on, preferences: { budget_category: 'medium' }, budget: '' })).toBeNull()
    expect(spendingStyleHint({ ...on, preferences: null, budget: '' })).toBeNull()
    // an older backend does not pass the style on
    expect(spendingStyleHint({ enabled: false, preferences: { budget_category: 'high' }, budget: '' })).toBeNull()
  })
})

describe('the Search form never turns the style into an amount', () => {
  const page = readFileSync(join(process.cwd(), 'src/pages/SearchPage.jsx'), 'utf8')
  it('has no style-to-dollars table and does not derive a style from the budget', () => {
    expect(page).not.toMatch(/BUDGET_TO_USD|USD_TO_BUDGET/)
    expect(page).not.toMatch(/budget_usd:\s*preferences/)
    expect(page).not.toMatch(/budget_category:/)
    expect(page).toMatch(/\.\.\.spendingStylePayload\(preferences, \{ backendKeeps: spendingStyleOn \}\)/)
  })
  it('says what the budget covers under each budget field', () => {
    expect(page.match(/t\('form\.budgetHelp'\)/g)).toHaveLength(3)
    expect(page.match(/type="number" value=\{\w+\.budget_usd\}/g)).toHaveLength(3)
    const importPreview = readFileSync(join(process.cwd(), 'src/components/import/ImportPreview.jsx'), 'utf8')
    expect(importPreview.match(/t\('form\.budgetHelp'\)/g)).toHaveLength(1)
  })
})

describe('wording in every language', () => {
  const LANGS = ['en', 'es', 'de', 'fr', 'hi', 'zh', 'bn']
  const load = (lang, ns) => JSON.parse(readFileSync(join(process.cwd(), `src/i18n/locales/${lang}/${ns}.json`), 'utf8'))
  it.each(LANGS)('%s has the budget and spending-style sentences, with no amount in them', (lang) => {
    const form = load(lang, 'search').form
    const budget = load(lang, 'account').prefs.budget
    for (const text of [form.budgetHelp, form.budgetStyleHint, form.styleLow, form.styleHigh,
      budget.section, budget.category, budget.help, budget.low.label, budget.medium.label, budget.high.label,
      budget.low.desc, budget.medium.desc, budget.high.desc, load(lang, 'onboarding').quiz.budget.title]) {
      expect(typeof text).toBe('string')
      expect(text.trim()).not.toBe('')
      expect(text).not.toMatch(/[$€₹¥]|\d{3}/)
    }
    expect(form.budgetStyleHint).toContain('{{style}}')
    // the Search form names the style exactly as Preferences does
    expect(form.styleLow).toBe(budget.low.label)
    expect(form.styleHigh).toBe(budget.high.label)
  })
  it('English says it plainly', () => {
    expect(load('en', 'search').form.budgetHelp).toBe('For the whole trip and everyone travelling.')
    expect(load('en', 'account').prefs.budget.section).toBe('Spending style')
    expect(load('en', 'onboarding').quiz.budget.title).toBe("What's your usual spending style?")
  })
})
