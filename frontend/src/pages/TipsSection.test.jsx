// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { TipsSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const data = {
  tips: [
    { title: 'Carry small cash', body: 'Many stalls are cash-only.', category: 'Money', severity: 'info' },
    { title: 'Tap to ride', body: 'Get a transit card.', category: 'Money', severity: 'info' },
    { title: 'Dress modestly', body: 'Cover shoulders at temples.', category: 'Culture', severity: 'warning' },
    { title: 'Tap water ok', body: 'Safe to drink.', category: 'Health', severity: 'info' },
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
const allChip = () => container.querySelector('[data-tid="results.tips.filter-all"]')
const catChips = () => [...container.querySelectorAll('[data-tid="results.tips.filter"]')]
const text = () => container.textContent
const click = (el) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))

describe('TipsSection — multi-select category filter', () => {
  it('renders an All chip plus one chip per category and shows all tips by default', () => {
    render()
    expect(allChip().getAttribute('aria-pressed')).toBe('true')
    const chips = catChips()
    expect(chips.map((b) => b.textContent.replace(/\d+$/, ''))).toEqual(['Money', 'Culture', 'Health'])
    // All categories pressed=false by default (empty selection = show all).
    expect(chips.every((b) => b.getAttribute('aria-pressed') === 'false')).toBe(true)
    // Every tip is shown.
    expect(text()).toContain('Carry small cash')
    expect(text()).toContain('Dress modestly')
    expect(text()).toContain('Tap water ok')
  })

  it('narrows to a single selected category', () => {
    render()
    click(catChips()[1]) // Culture
    expect(catChips()[1].getAttribute('aria-pressed')).toBe('true')
    expect(allChip().getAttribute('aria-pressed')).toBe('false')
    expect(text()).toContain('Dress modestly')
    expect(text()).not.toContain('Carry small cash')
    expect(text()).not.toContain('Tap water ok')
  })

  it('shows the union of multiple selected categories (multi-select)', () => {
    render()
    click(catChips()[0]) // Money
    click(catChips()[2]) // Health
    expect(catChips()[0].getAttribute('aria-pressed')).toBe('true')
    expect(catChips()[2].getAttribute('aria-pressed')).toBe('true')
    expect(text()).toContain('Carry small cash') // Money
    expect(text()).toContain('Tap to ride') // Money
    expect(text()).toContain('Tap water ok') // Health
    expect(text()).not.toContain('Dress modestly') // Culture excluded
  })

  it('toggling a selected category off reverts to showing all', () => {
    render()
    const money = () => catChips()[0]
    click(money())
    expect(text()).not.toContain('Dress modestly')
    click(money()) // toggle off → empty selection → show all
    expect(allChip().getAttribute('aria-pressed')).toBe('true')
    expect(text()).toContain('Dress modestly')
  })

  it('the All chip clears every selection', () => {
    render()
    click(catChips()[1])
    expect(allChip().getAttribute('aria-pressed')).toBe('false')
    click(allChip())
    expect(allChip().getAttribute('aria-pressed')).toBe('true')
    expect(catChips().every((b) => b.getAttribute('aria-pressed') === 'false')).toBe(true)
    expect(text()).toContain('Dress modestly')
    expect(text()).toContain('Carry small cash')
  })

  it('shows no filter row when there is a single category', () => {
    render({ data: { tips: [{ title: 'Solo tip', body: 'x', category: 'Money', severity: 'info' }] } })
    expect(allChip()).toBeNull()
    expect(catChips().length).toBe(0)
    expect(text()).toContain('Solo tip')
  })

  it('adds a tip to the plan via its per-item Add button', () => {
    const onSelect = vi.fn()
    render({ onSelect })
    const addBtn = container.querySelector('[data-tid="results.tip.add"]')
    expect(addBtn).not.toBeNull()
    click(addBtn)
    expect(onSelect).toHaveBeenCalledWith('tips', expect.objectContaining({ title: 'Carry small cash' }))
  })

  it('reflects a tip already in the plan as selected', () => {
    render({ selections: { tips: [{ title: 'Carry small cash' }] } })
    const addBtn = container.querySelector('[data-tid="results.tip.add"]')
    // Selected tips render the "in plan" affordance (amber), not the add icon.
    expect(addBtn.className).toContain('bg-amber-500')
  })
})
