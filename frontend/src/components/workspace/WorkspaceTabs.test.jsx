// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import WorkspaceTabs from './WorkspaceTabs'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const TABS = [
  { id: 'discover', label: 'Discover' },
  { id: 'itinerary', label: 'Itinerary Studio' },
  { id: 'wallet', label: 'Logistics & Wallet' },
  { id: 'deals', label: 'Deals & Budget' },
]

describe('WorkspaceTabs', () => {
  let container, root
  const render = (props) => act(() => root.render(<WorkspaceTabs tabs={TABS} ariaLabel="Workspace" {...props} />))
  const tab = (id) => container.querySelector(`[data-tid="workspace.tab.${id}"]`)

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('renders a tablist with one tab per entry', () => {
    render({ value: 'discover', onChange: () => {} })
    const list = container.querySelector('[role="tablist"]')
    expect(list.getAttribute('aria-label')).toBe('Workspace')
    expect(container.querySelectorAll('[role="tab"]')).toHaveLength(4)
    expect(tab('itinerary').textContent).toContain('Itinerary Studio')
  })

  it('marks the active tab selected and keeps only it in the tab order', () => {
    render({ value: 'wallet', onChange: () => {} })
    expect(tab('wallet').getAttribute('aria-selected')).toBe('true')
    expect(tab('wallet').getAttribute('tabindex')).toBe('0')
    expect(tab('discover').getAttribute('aria-selected')).toBe('false')
    expect(tab('discover').getAttribute('tabindex')).toBe('-1')
    expect(tab('wallet').getAttribute('aria-controls')).toBe('workspace-panel-wallet')
  })

  it('calls onChange when a tab is clicked', () => {
    let picked = null
    render({ value: 'discover', onChange: (id) => { picked = id } })
    act(() => tab('deals').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(picked).toBe('deals')
  })

  it('ArrowRight moves to the next tab, wrapping at the end', () => {
    let picked = null
    render({ value: 'deals', onChange: (id) => { picked = id } })
    const list = container.querySelector('[role="tablist"]')
    act(() => list.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })))
    expect(picked).toBe('discover')
  })

  it('ArrowLeft moves to the previous tab, wrapping at the start', () => {
    let picked = null
    render({ value: 'discover', onChange: (id) => { picked = id } })
    const list = container.querySelector('[role="tablist"]')
    act(() => list.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true })))
    expect(picked).toBe('deals')
  })

  it('renders an optional count badge', () => {
    render({ value: 'discover', onChange: () => {}, tabs: [{ id: 'discover', label: 'Discover', badge: 3 }] })
    expect(tab('discover').textContent).toContain('3')
  })
})
