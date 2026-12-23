// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { ConfidenceBanner } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const sub = (score, label, { weight, why, tip, note } = {}) => ({
  score,
  max: 20,
  label,
  note: note ?? `${label} note`,
  ...(weight !== undefined ? { weight } : {}),
  ...(why !== undefined ? { why } : {}),
  ...(tip !== undefined ? { tip } : {}),
})

// A full new-backend sub_scores block (weight/why/tip present).
const newSubs = (prefix = '') => ({
  visa_ease: sub(20, 'Visa Ease', { weight: 0.25, why: `${prefix}visa why`, tip: null }),
  safety: sub(16, 'Safety', { weight: 0.30, why: `${prefix}safety why`, tip: `${prefix}stay safe` }),
  english_friendliness: sub(14, 'English Friendliness', { weight: 0.10, why: `${prefix}english why`, tip: null }),
  cost_vs_budget: sub(12, 'Cost vs Budget', { weight: 0.20, why: `${prefix}cost why`, tip: `${prefix}set a budget` }),
  tourist_infrastructure: sub(15, 'Infrastructure', { weight: 0.15, why: `${prefix}infra why`, tip: null }),
})

const methodology = {
  summary: 'Travel Ease is a 0-100 score computed from weighted factors.',
  formula: 'total = round(100 * sum(sub.score / sub.max * sub.weight))',
  weights: { visa_ease: 0.25, safety: 0.30 },
  grades: { green: 'total >= 71', amber: '41 <= total <= 70', red: 'total < 41' },
}

const singleNew = {
  total: 78,
  grade: 'green',
  destination: 'Tokyo',
  sub_scores: newSubs(),
  destinations: [{ destination: 'Tokyo', known: true, total: 78, grade: 'green', sub_scores: newSubs() }],
  overall: { total: 78, grade: 'green' },
  methodology,
  unknown_destinations: [],
}

const multiNew = {
  total: 62,
  grade: 'amber',
  destination: '2 destinations',
  sub_scores: newSubs('combined '),
  destinations: [
    { destination: 'Tokyo', known: true, total: 78, grade: 'green', sub_scores: newSubs('tokyo ') },
    { destination: 'Cairo', known: true, total: 46, grade: 'amber', sub_scores: newSubs('cairo ') },
  ],
  overall: { total: 62, grade: 'amber' },
  methodology,
  unknown_destinations: ['Atlantis'],
}

// Old backend: flat top-level fields only, sub_scores without weight/why/tip.
const oldBackend = {
  total: 55,
  grade: 'amber',
  destination: 'Lisbon',
  sub_scores: {
    visa_ease: { score: 20, max: 20, label: 'Visa Ease', note: 'Visa-free entry' },
    safety: { score: 16, max: 20, label: 'Safety', note: 'Generally safe' },
    cost_vs_budget: { score: 12, max: 20, label: 'Cost vs Budget', note: 'Mid-range' },
  },
}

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

const render = (data) => act(() => root.render(<ConfidenceBanner data={data} />))
const text = () => container.textContent
const toggle = () => container.querySelector('[data-tid="results.confidence.toggle"]')
const click = (el) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))

describe('ConfidenceBanner — single destination (new backend)', () => {
  it('renders the single-destination header, total, grade badge and factor list', () => {
    render(singleNew)
    expect(text()).toContain('Travel Ease Score')
    expect(text()).toContain('78')
    expect(text()).toContain('Tokyo')
    expect(text()).toContain('Easy') // green grade label
    // all five factors shown in the compact grid
    expect(text()).toContain('Visa Ease')
    expect(text()).toContain('Safety')
    expect(text()).toContain('English Friendliness')
    // collapsed: no per-destination section, no weights yet
    expect(text()).not.toContain('By destination')
    expect(text()).not.toContain('% of score')
  })

  it('shows weights, "why" rationale, tips and methodology when expanded', () => {
    render(singleNew)
    click(toggle())
    expect(text()).toContain('25% of score') // visa weight 0.25
    expect(text()).toContain('30% of score') // safety weight 0.30
    expect(text()).toContain('safety why')   // rationale
    expect(text()).toContain('stay safe')    // actionable tip
    expect(text()).toContain('Tip')          // tip is clearly labelled
    expect(text()).toContain('How this score works')
    expect(text()).toContain('Travel Ease is a 0-100 score')
    expect(text()).toContain('Grade thresholds')
  })

  it('offers a bottom "Hide details" button that collapses the panel without the top toggle', () => {
    render(singleNew)
    const hide = () => container.querySelector('[data-tid="results.confidence.hide"]')
    expect(hide()).toBeNull() // only present once expanded
    click(toggle())
    expect(hide()).not.toBeNull()
    expect(text()).toContain('25% of score') // panel open
    click(hide())
    expect(hide()).toBeNull() // collapsed again
    expect(text()).not.toContain('25% of score')
  })
})

describe('ConfidenceBanner — multi destination (new backend)', () => {
  it('shows the cumulative overall score prominently and no per-destination list when collapsed', () => {
    render(multiNew)
    expect(text()).toContain('Overall trip ease')
    expect(text()).toContain('62')
    expect(text()).toContain('2 destinations')
    expect(text()).toContain('Moderate') // amber grade
    expect(text()).not.toContain('By destination')
  })

  it('shows a per-destination breakdown with each total, grade and weights when expanded', () => {
    render(multiNew)
    click(toggle())
    expect(text()).toContain('By destination')
    expect(text()).toContain('Tokyo')
    expect(text()).toContain('Cairo')
    expect(text()).toContain('78') // Tokyo total
    expect(text()).toContain('46') // Cairo total
    expect(text()).toContain('25% of score')
    expect(text()).toContain('Not yet rated: Atlantis') // unknown destinations surfaced
  })
})

describe('ConfidenceBanner — old backend (feature-detection)', () => {
  it('renders the single view from top-level fields without crashing', () => {
    render(oldBackend)
    expect(text()).toContain('Travel Ease Score')
    expect(text()).toContain('55')
    expect(text()).toContain('Lisbon')
    expect(text()).toContain('Visa Ease')
    expect(text()).not.toContain('By destination')
  })

  it('omits weights, why and methodology when expanded (fields absent)', () => {
    render(oldBackend)
    click(toggle())
    expect(text()).toContain('Generally safe') // note still shown
    expect(text()).not.toContain('% of score')
    expect(text()).not.toContain('How this score works')
    expect(text()).not.toContain('Grade thresholds')
  })

  it('returns null for missing data', () => {
    render(null)
    expect(container.textContent).toBe('')
  })
})
