// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import {
  StressTestSection, ReviewProgress, optimizableFindings, advisoryFindings, optimizationsPatch, mitigatedResolution, reviewProgressText, MAX_OPTIMIZATIONS,
} from './TripOptimization'
import i18n from '../../i18n'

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

  // ── The review loop's three end states ──────────────────────────────────
  const VISA = { id: 'visa-too-slow', severity: 'high', unresolved: true, advisory: true, actionable_in_itinerary: false, category: 'visa',
    title: 'The visa takes 30 days and you leave in 10', detail: 'Standard processing is 30 days.', suggestion: 'Apply for the expedited e-visa today.' }
  const OPEN = { id: 'timing-museum-closed', severity: 'high', unresolved: true, actionable_in_itinerary: true, category: 'timing', day_number: 2,
    title: 'The museum is closed on Monday', detail: 'Day 2 is a Monday.', suggestion: 'Move the museum to Day 3.' }
  const MEDIUM = { id: 'm1', severity: 'medium', actionable_in_itinerary: true, category: 'pacing', title: 'Medium one', suggestion: 'Slow down' }
  const reviewed = (findings, extra = {}) => ({
    overall: 'amber', score: 80, summary: 'Audit', findings, mitigated: [], iterations: 1, revisions: 0,
    rounds: 0, max_rounds: 5, resolved: true, stop_reason: 'clean', fallback: false, ...extra,
  })
  const pills = () => [...container.querySelectorAll('span.rounded-full')].map((el) => el.textContent.trim())

  it('clean: fixed risks are listed as fixed and no high risk is on screen', () => {
    render({ data: reviewed([MEDIUM], {
      score: 92, overall: 'green', rounds: 2, iterations: 3, revisions: 2,
      mitigated: [{ id: 'x1', title: 'Red-eye then 9am tour', severity: 'high', resolution: 'Moved the tour to day 2' }],
    }) })
    expect(text()).toContain('Resolved automatically (1)')
    expect(text()).not.toContain('Still needs your attention')
    expect(text()).not.toContain('Only you can act on these')
    expect(container.querySelector('[data-testid="review-open"]')).toBeNull()
    expect(pills()).not.toContain('High')
    expect(boxes()).toHaveLength(1)
  })

  it('advisory only: a calm sentence with what to do, never a high-risk card, never selectable', () => {
    render({ data: reviewed([VISA]) })
    const notes = container.querySelector('[data-tid="optimization.advisories"]')
    expect(notes.textContent).toContain('Only you can act on these')
    expect(notes.textContent).toContain('The visa takes 30 days and you leave in 10')
    expect(notes.textContent).toContain('What to do: Apply for the expedited e-visa today.')
    // nothing is dropped, and nothing is dressed up as a risk in the plan
    expect(notes.querySelector('span.rounded-full')).toBeNull()
    expect(notes.querySelector('input')).toBeNull()
    expect(pills()).not.toContain('High')
    expect(text()).not.toContain('Still needs your attention')
    expect(text()).not.toContain("Couldn't be fixed automatically")
    expect(boxes()).toHaveLength(0)
    expect(replanButton()).toBeNull()
    expect(container.querySelector('[data-testid="review-open"]')).toBeNull()
    // "every high-risk issue has already been fixed" would not be true here
    expect(text()).toContain('Nothing left to fix in the plan itself.')
    expect(text()).not.toContain('every high-risk issue has already been fixed')
    expect(advisoryFindings(reviewed([VISA, MEDIUM])).map((e) => e.key)).toEqual(['visa-too-slow'])
    expect(optimizableFindings(reviewed([VISA, MEDIUM])).map((e) => e.key)).toEqual(['m1'])
  })

  it('open issue: said plainly, listed first, selectable for a re-plan, without a High pill', () => {
    const onReplan = vi.fn()
    render({ data: reviewed([MEDIUM, OPEN, VISA], { resolved: false, stop_reason: 'cap', rounds: 5, score: 52, overall: 'red' }), onReplan })
    expect(container.querySelector('[data-testid="review-open"]').textContent)
      .toBe('1 issue is still open: our review could not fix it in the plan. It is listed first below.')
    expect(text()).toContain('Still needs your attention')
    expect(text()).toContain('Our review could not fix this one. Select it and re-plan, or change this part of the plan yourself and re-check.')
    expect(text()).not.toContain("Couldn't be fixed automatically")
    expect(text().indexOf('The museum is closed on Monday')).toBeLessThan(text().indexOf('Medium one'))
    expect(pills()).not.toContain('High')
    expect(pills()).toContain('Medium')
    // the advisory is beside it, not among the selectable findings
    expect(boxes()).toHaveLength(2)
    act(() => boxes()[0].click())
    act(() => replanButton().click())
    expect(onReplan).toHaveBeenCalledWith({ optimizations: [
      { id: 'timing-museum-closed', title: 'The museum is closed on Monday', detail: 'Move the museum to Day 3.', category: 'timing' },
    ] })
  })

  it('an older backend (no `resolved`) keeps its look for an unresolved high', () => {
    render({ data: NEW })
    expect(pills()).toContain('High')
    expect(container.querySelector('[data-testid="review-open"]')).toBeNull()
    expect(container.querySelector('[data-tid="optimization.advisories"]')).toBeNull()
  })

  it('says a rule-based fix in the reader\'s language, and the server\'s sentence otherwise', () => {
    const t = i18n.getFixedT('en', 'sections')
    const moved = { resolution: 'SERVER', fix: { code: 'moved', activity: 'Louvre', from_day: 1, to_day: 2 } }
    expect(mitigatedResolution(moved, t)).toBe('Moved “Louvre” from Day 1 to Day 2.')
    expect(mitigatedResolution({ resolution: 'SERVER', fix: { code: 'swapped', activity: 'Louvre', with_activity: 'Orsay', from_day: 1, to_day: 2 } }, t))
      .toBe('Swapped “Louvre” (Day 1) with “Orsay” (Day 2).')
    expect(mitigatedResolution({ resolution: 'SERVER', fix: { code: 'removed', activity: 'Louvre', from_day: 1 } }, t)).toBe('Removed “Louvre” from Day 1.')
    expect(mitigatedResolution({ resolution: 'SERVER', fix: { code: 'teleported', activity: 'Louvre' } }, t)).toBe('SERVER')
    expect(mitigatedResolution({ resolution: 'SERVER', fix: { code: 'moved', activity: 'Louvre', from_day: 1 } }, t)).toBe('SERVER')
    expect(mitigatedResolution({ resolution: 'SERVER', fix: { code: 'removed', activity: 'Louvre' } }, t)).toBe('SERVER')
    expect(mitigatedResolution({ resolution: 'SERVER' }, t)).toBe('SERVER')
    render({ data: reviewed([], { mitigated: [{ id: 'x', title: 'Closed on Monday', severity: 'high', ...moved }], fallback: true }) })
    expect(text()).toContain('Moved “Louvre” from Day 1 to Day 2.')
    expect(text()).not.toContain('SERVER')
  })

  it('tells the traveller what the review is doing, round by round', () => {
    const t = i18n.getFixedT('en', 'sections')
    expect(reviewProgressText(null, t)).toBe('Reviewing your itinerary for risks…')
    expect(reviewProgressText({ phase: 'revising', round: 3, max_rounds: 5, high: 2 }, t)).toBe('Review round 3 of up to 5: fixing 2 high risks')
    expect(reviewProgressText({ phase: 'revising', round: 1, max_rounds: 5, high: 1 }, t)).toBe('Review round 1 of up to 5: fixing 1 high risk')
    expect(reviewProgressText({ phase: 'checking', round: 3, max_rounds: 5, high: 2 }, t)).toBe('Review round 3 of up to 5: checking the revised plan')
    expect(reviewProgressText({ phase: 'fallback', round: 5, max_rounds: 5, high: 1 }, t))
      .toBe('Last step of the review: making a direct fix and checking the plan once more')
    // a malformed event never prints "round undefined"
    expect(reviewProgressText({ phase: 'revising', round: 'x', max_rounds: 5 }, t)).toBe('Reviewing your itinerary for risks…')
    expect(reviewProgressText({ phase: 'revising', round: 2, max_rounds: 5, high: 0 }, t)).toBe('Reviewing your itinerary for risks…')
    act(() => root.render(<ReviewProgress progress={{ phase: 'revising', round: 2, max_rounds: 5, high: 3 }} />))
    const line = container.querySelector('[data-tid="optimization.progress"]')
    expect(line.getAttribute('role')).toBe('status')
    expect(line.textContent).toBe('Review round 2 of up to 5: fixing 3 high risks')
  })

  it('shows the unavailable message without data', () => {
    render({ data: null })
    expect(text()).toContain('Trip Optimization is unavailable')
  })
})
