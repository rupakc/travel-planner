import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'

// Source-level contract (like ConsentPrompt's overlay-stacking test): the global Trip co-pilot
// launcher must never sit on top of a page's bottom-right "My Plan" pill, on any screen size.
const read = (f) => readFileSync(new URL(f, import.meta.url), 'utf8')
const classOf = (src, tid) => (new RegExp(`data-tid="${tid}"[\\s\\S]*?className="([^"]*)"`).exec(src) || [, ''])[1]
const bottom = (c) => Number((/(?:^|\s)bottom-(\d+)/.exec(c) || [, NaN])[1])
const right = (c) => Number((/(?:^|\s)right-(\d+)/.exec(c) || [, NaN])[1])

describe('floating launcher stacking (co-pilot vs My Plan)', () => {
  const provider = read('./CoPilotProvider.jsx')
  const results = read('../pages/ResultsPage.jsx')
  const copilot = classOf(provider, 'page.copilot-open')
  const myPlan = classOf(results, 'page.my-plan')

  it('stacks the co-pilot above the My Plan pill, aligned to the same right edge', () => {
    expect(bottom(copilot)).toBeGreaterThan(bottom(myPlan))
    expect(right(copilot)).toBe(right(myPlan))
  })

  it('does not fall back onto the My Plan corner on desktop (the reported bug)', () => {
    // The old `sm:bottom-6` dropped the launcher back to the My Plan slot on wide screens.
    expect(copilot).not.toMatch(/sm:bottom-6\b/)
  })

  it('hides the launcher on the full Chat page (redundant + its own plan pill lives there)', () => {
    expect(provider).toMatch(/onChatPage\s*=\s*location\.pathname\s*===\s*'\/chat'/)
    expect(provider).toMatch(/!isOpen && !onChatPage/)
  })
})
