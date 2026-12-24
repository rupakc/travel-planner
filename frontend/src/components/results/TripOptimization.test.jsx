// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { StressTestSection, optimizableFindings, optimizationsPatch, MAX_OPTIMIZATIONS } from './TripOptimization'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const OLD = {
  overall: 'amber', summary: 'Old audit', score: 61,
  findings: [
    { severity: 'low', category: 'timing', issue: 'Low old', suggestion: 'Tweak it' },
    { severity: 'high', category: 'pacing', issue: 'High old', suggestion: 'Slow down' },
  ],
}

const NEW = {
  overall: 'green', summary: 'Optimized audit', score: 88, iterations: 2,
  findings: [
    { id: 'l1', severity: 'low', category: 'budget', title: 'Low one', detail: 'Low detail', suggestion: 'Book ahead' },
    { id: 'm1', severity: 'medium', category: 'weather', title: 'Medium one', detail: 'Rain on day 3', suggestion: 'Swap day 3 and 4' },
    { id: 'h-fixed', severity: 'high', title: 'Should not show (already handled)' },
    { id: 'h2', severity: 'high', unresolved: true, category: 'visa', title: 'Unresolved high', suggestion: 'Apply now' },
    { id: 'm2', severity: 'medium', title: 'Medium two', detail: 'Tight transfer' },
  ],
  mitigated: [
    { id: 'x1', title: 'Red-eye then 9am tour', severity: 'high', resolution: 'Moved the tour to day 2' },
  ],
}

describe('TripOptimization helpers', () => {
  it('keeps medium/low and unresolved high, sorted by severity', () => {
    expect(optimizableFindings(NEW).map((e) => e.key)).toEqual(['h2', 'm1', 'm2', 'l1'])
  })
  it('builds the C1 optimizations patch', () => {
    const entries = optimizableFindings(NEW)
    expect(optimizationsPatch([entries[1], entries[2]])).toEqual({
      optimizations: [
        { id: 'm1', title: 'Medium one', detail: 'Swap day 3 and 4', category: 'weather' },
        { id: 'm2', title: 'Medium two', detail: 'Tight transfer', category: 'medium' },
      ],
    })
  })
  it('caps the patch at the contract maximum', () => {
    const many = { findings: Array.from({ length: 20 }, (_, i) => ({ id: `f${i}`, severity: 'low', title: `F${i}` })), mitigated: [] }
    expect(optimizationsPatch(optimizableFindings(many)).optimizations).toHaveLength(MAX_OPTIMIZATIONS)
  })
})

describe('StressTestSection (Trip Optimization)', () => {
  let container, root
  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  const render = (props) => act(() => root.render(<StressTestSection replanEnabled onReplan={() => {}} onRecheck={() => {}} {...props} />))
  const text = () => container.textContent
  const boxes = () => [...container.querySelectorAll('input[type="checkbox"]')]
  const button = (re) => [...container.querySelectorAll('button')].find((b) => re.test(b.textContent))
  const replanButton = () => container.querySelector('[data-tid="optimization.replan"]')

  it('shows the rule-based budget check as one sentence, and nothing for an older backend', () => {
    const NEW = { overall: 'green', score: 92, findings: [], mitigated: [], iterations: 1, revisions: 0 }
    render({ data: NEW })
    expect(container.querySelector('[data-testid="budget-check"]')).toBeNull()
    render({ data: { ...NEW, budget_check: { verdict: 'may_be_over', limit: 3000, lo: 4000, hi: 5200, unknown: 0 } } })
    const line = container.querySelector('[data-testid="budget-check"]')
    expect(line.textContent).toBe('Budget check: even the cheapest options come to about $4,000 for the whole party. Your budget is $3,000. These are estimates.')
    // a sentence, not a chip: no badge-like element is added for it
    expect(line.tagName).toBe('P')
  })

  it('writes a rule-based finding in the reader\'s language from its code', () => {
    const engine = { id: 'budget-over-budget-ledger', origin: 'engine', code: 'over_budget', certainty: 'may_clash', severity: 'medium', category: 'budget',
      title: 'SERVER TITLE', detail: 'SERVER DETAIL', suggestion: '', params: { total: 4000, limit: 3000 } }
    render({ data: { overall: 'green', score: 92, findings: [engine], mitigated: [], iterations: 1, revisions: 0 } })
    expect(text()).toContain('The trip may cost more than your budget')
    expect(text()).toContain('$4,000')
    expect(text()).not.toContain('SERVER TITLE')
  })

  it('keeps the old-backend display: every finding, read-only, by severity', () => {
    render({ data: OLD })
    expect(text()).toContain('High old')
    expect(text()).toContain('Low old')
    expect(text().indexOf('High old')).toBeLessThan(text().indexOf('Low old'))
    expect(boxes()).toHaveLength(0)
    expect(replanButton()).toBeNull()
    expect(text()).not.toContain('Resolved automatically')
  })

  it('lists only medium/low (+ unresolved high) when mitigated is present', () => {
    render({ data: NEW })
    expect(text()).toContain('Medium one')
    expect(text()).toContain('Low one')
    expect(text()).toContain('Unresolved high')
    expect(text()).toContain("Couldn't be fixed automatically")
    expect(text()).not.toContain('Should not show')
    expect(text()).toContain('Worth a look')
    expect(text()).toContain('Nice to have')
    expect(text()).toContain('Still needs your attention')
    expect(boxes()).toHaveLength(4)
    expect(container.querySelector('fieldset legend').textContent).toBe('Fine-tune your trip')
  })

  it('shows a collapsed resolved panel with resolutions and iterations', () => {
    render({ data: NEW })
    const details = container.querySelector('details[data-tid="optimization.resolved"]')
    expect(details).not.toBeNull()
    expect(details.open).toBe(false)
    expect(details.querySelector('summary').textContent).toContain('Resolved automatically (1)')
    expect(details.textContent).toContain('Moved the tour to day 2')
    expect(details.textContent).toContain('Refined in 2 rounds of adversarial review')
    expect(text()).toContain('1 high risk fixed')
  })

  it('disables re-plan at zero, then sends the selected suggestions', () => {
    const onReplan = vi.fn()
    render({ data: NEW, onReplan })
    expect(replanButton().disabled).toBe(true)
    expect(text()).toContain('Select suggestions to re-plan with')
    const [, m1, m2] = boxes()
    act(() => m1.click())
    act(() => m2.click())
    expect(container.querySelector('[aria-live="polite"]').textContent).toContain('2 suggestions selected')
    expect(replanButton().textContent).toBe('Re-plan with 2 selected')
    expect(replanButton().disabled).toBe(false)
    act(() => replanButton().click())
    expect(onReplan).toHaveBeenCalledTimes(1)
    expect(onReplan).toHaveBeenCalledWith({
      optimizations: [
        { id: 'm1', title: 'Medium one', detail: 'Swap day 3 and 4', category: 'weather' },
        { id: 'm2', title: 'Medium two', detail: 'Tight transfer', category: 'medium' },
      ],
    })
    // One re-plan per click: the button shows progress and stays disabled.
    expect(replanButton().disabled).toBe(true)
    expect(replanButton().textContent).toContain('Re-planning your trip')
  })

  it('select all / clear', () => {
    render({ data: NEW })
    act(() => button(/^Select all$/).click())
    expect(boxes().every((b) => b.checked)).toBe(true)
    expect(replanButton().textContent).toBe('Re-plan with 4 selected')
    act(() => button(/^Clear$/).click())
    expect(boxes().some((b) => b.checked)).toBe(false)
    expect(replanButton().disabled).toBe(true)
  })

  it('hides selection when the feature flag is off or no handler is given', () => {
    render({ data: NEW, replanEnabled: false })
    expect(boxes()).toHaveLength(0)
    expect(replanButton()).toBeNull()
    expect(text()).toContain('Medium one')
    render({ data: NEW, onReplan: null })
    expect(boxes()).toHaveLength(0)
  })

  it('says all clear when every issue was mitigated', () => {
    render({ data: { ...NEW, findings: [] } })
    expect(text()).toContain('every high-risk issue has already been fixed')
    expect(replanButton()).toBeNull()
  })

  it('keeps the re-check flow working with the new shape', () => {
    const onRecheck = vi.fn()
    render({ data: NEW, layoutMoved: true, onRecheck })
    const recheck = button(/Re-check my edited plan/)
    act(() => recheck.click())
    expect(onRecheck).toHaveBeenCalledTimes(1)
    // A re-check of the edited plan (no `mitigated`) shows the classic list.
    render({ data: NEW, layoutMoved: true, recheck: { data: OLD, stale: false } })
    expect(text()).toContain('High old')
    expect(text()).toContain('Checked against your edited itinerary')
    expect(boxes()).toHaveLength(0)
  })

  it('shows the unavailable message without data', () => {
    render({ data: null })
    expect(text()).toContain('Trip Optimization is unavailable')
  })
})
