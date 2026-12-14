// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import SectionSummary from './SectionSummary'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('SectionSummary', () => {
  let container, root
  const render = (props) => act(() => root.render(<SectionSummary {...props} />))
  const toggle = () => container.querySelector('[data-tid="workspace.summary.toggle"]')
  const body = () => container.querySelector('[data-tid="workspace.summary.body"]')

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('shows the TL;DR summary and bullets', () => {
    render({ title: 'Visa', summary: 'Visa-free for 90 days', bullets: ['Passport valid 6+ months', 'No fee'] })
    const el = container.querySelector('[data-tid="workspace.summary"]')
    expect(el.textContent).toContain('Visa-free for 90 days')
    expect(container.querySelectorAll('li')).toHaveLength(2)
  })

  it('maps each status to its traffic-light colour', () => {
    for (const [status, cls] of [['verified', 'bg-emerald-500'], ['partial', 'bg-amber-500'], ['conflict', 'bg-rose-500'], ['unverified', 'bg-gray-400']]) {
      render({ status, summary: 's' })
      expect(container.querySelector(`.${cls}`)).toBeTruthy()
    }
  })

  it('falls back to the unverified dot for an unknown status', () => {
    render({ status: 'nonsense', summary: 's' })
    expect(container.querySelector('.bg-gray-400')).toBeTruthy()
  })

  it('hides the full breakdown until toggled, then reveals it', () => {
    render({ summary: 's', toggleLabel: 'Read full breakdown', collapseLabel: 'Hide breakdown', children: <p>dense details</p> })
    expect(body()).toBeNull()
    expect(toggle().getAttribute('aria-expanded')).toBe('false')
    act(() => toggle().dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(body().textContent).toContain('dense details')
    expect(toggle().getAttribute('aria-expanded')).toBe('true')
    expect(toggle().textContent).toContain('Hide breakdown')
  })

  it('renders no toggle when there is no breakdown body', () => {
    render({ summary: 's' })
    expect(toggle()).toBeNull()
  })

  it('can start expanded', () => {
    render({ summary: 's', defaultOpen: true, children: <p>open now</p> })
    expect(body().textContent).toContain('open now')
  })
})
