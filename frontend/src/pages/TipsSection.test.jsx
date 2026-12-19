// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { TipsSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const data = {
  tips: [
    { title: 'Carry small cash', body: 'Many stalls are cash-only.', category: 'Money', severity: 'info' },
    { title: 'Tap to ride', body: 'Get a transit card.', category: 'Money', severity: 'info' },
    { title: 'Dress modestly', body: 'Cover shoulders at temples.', category: 'Culture', severity: 'warning' },
  ],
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

const render = (props = {}) =>
  act(() => root.render(<TipsSection data={data} selections={{ tips: [] }} onSelect={() => {}} {...props} />))
const tabs = () => [...container.querySelectorAll('[data-tid="results.tips.tab"]')]
const text = () => container.textContent
const click = (el) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))

describe('TipsSection — tabbed by category', () => {
  it('renders one tab per category and shows only the active category, switching on click', () => {
    render()
    const tabEls = tabs()
    expect(tabEls.map((b) => b.textContent.replace(/\d+$/, ''))).toEqual(['Money', 'Culture'])
    // First category active by default.
    expect(text()).toContain('Carry small cash')
    expect(text()).toContain('Tap to ride')
    expect(text()).not.toContain('Dress modestly')
    expect(tabEls[0].getAttribute('aria-selected')).toBe('true')
    // Switch to the second category.
    click(tabEls[1])
    const after = tabs()
    expect(after[1].getAttribute('aria-selected')).toBe('true')
    expect(text()).toContain('Dress modestly')
    expect(text()).not.toContain('Carry small cash')
  })

  it('shows no tab row when there is a single category', () => {
    render({ data: { tips: [{ title: 'Solo tip', body: 'x', category: 'Money', severity: 'info' }] } })
    expect(tabs().length).toBe(0)
    expect(text()).toContain('Solo tip')
  })
})
