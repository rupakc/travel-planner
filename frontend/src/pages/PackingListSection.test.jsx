// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { PackingListSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const data = {
  luggage_note: 'Pack light',
  total_items: 3,
  categories: [
    {
      name: 'Clothing',
      icon: '👕',
      items: [
        { item: 'T-shirts', essential: true, note: null },
        { item: 'Jacket', essential: false, note: 'for evenings' },
      ],
    },
    { name: 'Tech', icon: '🔌', items: [{ item: 'Charger', essential: true, note: null }] },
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
  localStorage.clear()
})

const render = (props = {}) =>
  act(() => root.render(
    <PackingListSection data={data} status="done" selections={null} onSavePacking={() => {}} {...props} />,
  ))
const text = () => container.textContent
const removeBtns = () => [...container.querySelectorAll('[data-tid="packing.item-remove"]')]
const click = (el) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))

describe('PackingListSection — removing suggested items', () => {
  it('renders a remove control for every item and hides a suggested item once removed, updating the count', () => {
    render()
    expect(text()).toContain('T-shirts')
    expect(text()).toContain('Jacket')
    expect(text()).toContain('0/3 items packed')
    const btns = removeBtns()
    expect(btns.length).toBe(3) // one per visible item
    click(btns[0]) // remove "T-shirts"
    expect(text()).not.toContain('T-shirts')
    expect(text()).toContain('Jacket')
    expect(text()).toContain('0/2 items packed')
  })

  it('persists the removal into the saved plan with a recomputed total', () => {
    const onSavePacking = vi.fn()
    render({ selections: { packing_list: { checked_items: {}, custom_items: {} } }, onSavePacking })
    click(removeBtns()[0]) // remove "T-shirts"
    expect(onSavePacking).toHaveBeenCalled()
    const saved = onSavePacking.mock.calls.at(-1)[0]
    expect(saved.removed_items['Clothing::T-shirts']).toBe(true)
    expect(saved.total_items).toBe(2)
  })

  it('honours removed_items from a loaded plan on mount', () => {
    render({ selections: { packing_list: { removed_items: { 'Clothing::Jacket': true } } } })
    expect(text()).toContain('T-shirts')
    expect(text()).not.toContain('Jacket')
    expect(text()).toContain('0/2 items packed')
  })

  it('a checked item that is removed no longer counts toward packed', () => {
    const onSavePacking = vi.fn()
    render({ selections: { packing_list: { checked_items: { 'Clothing::T-shirts': true }, custom_items: {} } }, onSavePacking })
    expect(text()).toContain('1/3 items packed')
    click(removeBtns()[0]) // remove the checked "T-shirts"
    expect(text()).toContain('0/2 items packed')
    const saved = onSavePacking.mock.calls.at(-1)[0]
    expect(saved.checked_count).toBe(0)
  })
})

describe('PackingListSection — baggage guidance', () => {
  const withBaggage = {
    ...data,
    baggage: {
      carry_on: 'One cabin bag up to ~7kg is usually allowed',
      checked: 'One checked bag often included on full-service carriers',
      notes: ['Liquids in carry-on limited to 100ml containers'],
      airlines: ['ANA', 'JAL'],
    },
  }

  it('renders the baggage block at the top, labelled as general guidance', () => {
    render({ data: withBaggage })
    expect(text()).toContain('Baggage guidance')
    expect(text()).toContain('Carry-on')
    expect(text()).toContain('Checked baggage')
    expect(text()).toContain('One cabin bag up to ~7kg is usually allowed')
    expect(text()).toContain('Liquids in carry-on limited to 100ml containers')
    expect(text()).toContain('confirm exact allowances and fees with your airline')
    expect(text()).toContain('ANA, JAL')
  })

  it('renders nothing for the baggage block when the backend omits it (old backend)', () => {
    render()
    expect(text()).not.toContain('Baggage guidance')
  })
})
