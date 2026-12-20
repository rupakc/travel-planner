import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'

// Source-level contract (like ConsentPrompt's overlay-stacking test): the global Trip co-pilot
// launcher's vertical offset is conditional. When a page's bottom-right "My Plan" pill is on
// screen (the Results view) the launcher must sit one slot ABOVE it so the two never overlap, on
// any screen size; on every other page there is no My Plan pill, so it drops to the (left-corner)
// Feedback pill's level and the two FABs line up across the bottom of the screen.
const read = (f) => readFileSync(new URL(f, import.meta.url), 'utf8')
const classOf = (src, tid) => (new RegExp(`data-tid="${tid}"[\\s\\S]*?className="([^"]*)"`).exec(src) || [, ''])[1]
const bottom = (c) => Number((/(?:^|\s)bottom-(\d+)/.exec(c) || [, NaN])[1])
const smBottom = (c) => Number((/(?:^|\s)sm:bottom-(\d+)/.exec(c) || [, NaN])[1])
const right = (c) => Number((/(?:^|\s)right-(\d+)/.exec(c) || [, NaN])[1])

describe('floating launcher stacking (co-pilot vs My Plan / Feedback)', () => {
  const provider = read('./CoPilotProvider.jsx')
  const results = read('../pages/ResultsPage.jsx')
  const feedback = read('../components/FeedbackWidget.jsx')
  const myPlan = classOf(results, 'page.my-plan')
  const feedbackPill = classOf(feedback, 'feedback.toggle')

  // The launcher offset is a ternary ('bottom-36 sm:bottom-24' when My Plan is
  // present, else 'bottom-20 sm:bottom-6'). Pull both class strings out of it.
  const offsets = [...provider.matchAll(/'(bottom-\d+ sm:bottom-\d+)'/g)].map((m) => m[1])
  const withMyPlan = offsets.find((o) => /\bbottom-36\b/.test(o))
  const withoutMyPlan = offsets.find((o) => /\bbottom-20\b/.test(o))

  it('stacks above the My Plan pill (Results view), aligned to the same right edge', () => {
    expect(withMyPlan).toBeTruthy()
    expect(bottom(withMyPlan)).toBeGreaterThan(bottom(myPlan))
    // Same right edge: both the launcher and the My Plan pill use right-6.
    expect(right(myPlan)).toBe(6)
    expect(provider).toMatch(/right-6/)
  })

  it('drops to the Feedback pill level on pages without a My Plan pill', () => {
    expect(withoutMyPlan).toBeTruthy()
    expect(bottom(withoutMyPlan)).toBe(bottom(feedbackPill))     // bottom-20 on mobile
    expect(smBottom(withoutMyPlan)).toBe(smBottom(feedbackPill)) // sm:bottom-6 on desktop
  })

  it('makes the offset conditional on whether the Results view (its pill) is on screen', () => {
    expect(provider).toMatch(/myPlanPresent/)
    expect(provider).toMatch(/launcherOffset/)
  })

  it('hides the launcher on the full Chat page (redundant + its own plan pill lives there)', () => {
    expect(provider).toMatch(/onChatPage\s*=\s*location\.pathname\s*===\s*'\/chat'/)
    expect(provider).toMatch(/!isOpen && !onChatPage/)
  })
})
