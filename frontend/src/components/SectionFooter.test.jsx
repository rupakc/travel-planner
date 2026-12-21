// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import '../i18n'
import SectionFooter from './SectionFooter'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('SectionFooter', () => {
  let container, root
  const render = (props) => act(() => root.render(<SectionFooter tidPrefix="discover.hotels" {...props} />))
  const top = () => container.querySelector('[data-tid="discover.hotels.top"]')
  const collapse = () => container.querySelector('[data-tid="discover.hotels.collapse"]')

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders both buttons with the right tids', () => {
    render({ onCollapse() {}, onScrollTop() {} })
    expect(top()).not.toBeNull()
    expect(collapse()).not.toBeNull()
    expect(top().tagName).toBe('BUTTON')
    expect(collapse().tagName).toBe('BUTTON')
  })

  it('has aria-labels on both buttons', () => {
    render({ onCollapse() {}, onScrollTop() {} })
    expect(top().getAttribute('aria-label')).toBe('Back to top')
    expect(collapse().getAttribute('aria-label')).toBe('Collapse section')
  })

  it('fires onScrollTop when the top button is clicked', () => {
    let scrolled = 0
    render({ onCollapse() {}, onScrollTop() { scrolled += 1 } })
    act(() => top().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })))
    expect(scrolled).toBe(1)
  })

  it('fires onCollapse when the collapse button is clicked', () => {
    let collapsed = 0
    render({ onCollapse() { collapsed += 1 }, onScrollTop() {} })
    act(() => collapse().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })))
    expect(collapsed).toBe(1)
  })

  it('uses the tidPrefix for both data-tids', () => {
    act(() => root.render(<SectionFooter tidPrefix="wallet.visa" onCollapse={() => {}} onScrollTop={() => {}} />))
    expect(container.querySelector('[data-tid="wallet.visa.top"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="wallet.visa.collapse"]')).not.toBeNull()
  })
})
