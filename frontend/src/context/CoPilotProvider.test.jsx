// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { readFileSync } from 'node:fs'

vi.mock('./AuthContext', () => ({ useAuth: () => ({ token: 't', preferences: null }) }))
vi.mock('../components/workspace/CoPilotDrawer', () => ({ default: () => null }))
vi.mock('../pages/ChatPage', () => ({ default: () => null }))

import CoPilotProvider from './CoPilotProvider'
import { SearchDataProvider, useSearchData } from './SearchDataContext'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
const read = (f) => readFileSync(`${process.cwd()}/src/${f}`, 'utf8')
const classOf = (src, tid) => (new RegExp(`data-tid="${tid}"[\\s\\S]*?className="([^"]*)"`).exec(src) || [, ''])[1]
const classes = (c) => c.split(/\s+/)

// The floating buttons (Feedback, My Plan, Trip co-pilot) line up because they share
// one height, defined once in index.css. On phones the journey's tab bar used to lift
// them with a separate rule per button: Feedback had none and the co-pilot's always
// left room for My Plan, so the two sat 60px apart on every page without My Plan.
describe('floating button heights', () => {
  const css = read('index.css').replace(/\/\*[\s\S]*?\*\//g, '')
  const buttons = {
    'My Plan': classOf(read('pages/ResultsPage.jsx'), 'page.my-plan'),
    Feedback: classOf(read('components/FeedbackWidget.jsx'), 'feedback.toggle'),
  }

  it.each(Object.entries(buttons))('%s sits on the shared level and sets no height of its own', (_, cls) => {
    expect(classes(cls)).toContain('fab-level')
    expect(cls).not.toMatch(/(^|[\s:])-?(bottom|inset|inset-y|top)-/)
  })

  it('no stylesheet rule positions a single button', () => {
    expect(css).not.toMatch(/data-tid/)
  })

  it('the raised level is always measured from the shared one', () => {
    expect(css).toMatch(/\.fab-level \{ bottom: var\(--fab-bottom\); \}/)
    expect(css).toMatch(/\.fab-level-raised \{ bottom: calc\(var\(--fab-bottom\) \+ var\(--fab-step\)\); \}/)
  })

  it('the tab bar moves the shared level, safe area included', () => {
    expect(css).toMatch(/body\[data-bottom-tabs\] \{\s*--fab-bottom: calc\(4\.75rem \+ env\(safe-area-inset-bottom, 0px\)\);/)
  })
})

describe('co-pilot launcher level', () => {
  let container, root
  beforeEach(() => {
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  function Results() {
    const { showResults } = useSearchData()
    useEffect(() => { showResults() }, [showResults])
    return null
  }
  const launcher = (searchShown, results, path = '/') => {
    act(() => root.render(
      <MemoryRouter initialEntries={[path]}>
        <SearchDataProvider>
          <CoPilotProvider searchShown={searchShown}>{results && <Results />}</CoPilotProvider>
        </SearchDataProvider>
      </MemoryRouter>))
    return classes(container.querySelector('[data-tid="page.copilot-open"]').className)
  }

  it.each([
    ['the search form (no My Plan)', true, false, '/explore'],
    ['another page while results are kept', false, true, '/alerts'],
    ['the Trips hub at / while results are kept', false, true, '/'],
  ])('is level with Feedback on %s', (_, shown, results, path) => {
    const cls = launcher(shown, results, path)
    expect(cls).toContain('fab-level')
    expect(cls).not.toContain('fab-level-raised')
    // Same height as the Feedback pill, so equal bottoms mean equal centres.
    expect(cls).toContain('h-10')
    expect(classOf(read('components/FeedbackWidget.jsx'), 'feedback.toggle')).toMatch(/\bh-10\b/)
  })

  it('is one step above My Plan on the Results view', () => {
    const cls = launcher(true, true, '/explore')
    expect(cls).toContain('fab-level-raised')
    expect(cls).not.toContain('fab-level')
    expect(cls).toContain('right-6')
  })
})

describe('co-pilot surfaces', () => {
  const provider = read('context/CoPilotProvider.jsx')

  it('hides the launcher while the drawer or the full co-pilot view is open (each owns its own controls)', () => {
    // Chat is no longer a route; the launcher hides when the drawer (isOpen) or the
    // full-screen co-pilot (expanded) is open, since both own their own plan pill/input.
    expect(provider).not.toMatch(/onChatPage/)
    expect(provider).not.toMatch(/'\/chat'/)
    expect(provider).toMatch(/!isOpen && !expanded/)
  })

  it('expand opens the full-screen co-pilot overlay (ChatPage) instead of navigating to /chat', () => {
    // The expanded view is a body-portal overlay at z-[100] above all chrome, and it
    // mounts the full ChatPage — no navigation, no /chat route.
    expect(provider).toMatch(/onExpand=\{openExpanded\}/)
    expect(provider).toMatch(/z-\[100\]/)
    expect(provider).toMatch(/<ChatPage embedded seed=\{expandSeed\}/)
    expect(provider).not.toMatch(/navigate\(/)
  })
})
