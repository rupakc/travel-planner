// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import TransportModePicker from './TransportModePicker'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('TransportModePicker', () => {
  let container, root
  const render = (props) =>
    act(() => root.render(<TransportModePicker onChange={() => {}} {...props} />))
  const chips = () => [...container.querySelectorAll('button[data-tid^="search.transport-"]')]

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders the four mode chips in order', () => {
    render({ value: [] })
    expect(chips().map((b) => b.getAttribute('data-tid'))).toEqual([
      'search.transport-flight',
      'search.transport-train',
      'search.transport-bus',
      'search.transport-car',
    ])
  })

  it('marks selected modes via aria-checked', () => {
    render({ value: ['train'] })
    expect(
      container.querySelector('[data-tid="search.transport-train"]').getAttribute('aria-checked'),
    ).toBe('true')
    expect(
      container.querySelector('[data-tid="search.transport-flight"]').getAttribute('aria-checked'),
    ).toBe('false')
  })

  it('toggles a mode on click (adds, then removes)', () => {
    let value = ['flight']
    const onChange = (next) => {
      value = next
      render({ value, onChange })
    }
    render({ value, onChange })
    act(() =>
      container
        .querySelector('[data-tid="search.transport-train"]')
        .dispatchEvent(new MouseEvent('click', { bubbles: true })),
    )
    expect(value).toEqual(['flight', 'train'])
    act(() =>
      container
        .querySelector('[data-tid="search.transport-flight"]')
        .dispatchEvent(new MouseEvent('click', { bubbles: true })),
    )
    expect(value).toEqual(['train'])
  })

  it('renders nothing when hidden', () => {
    render({ value: [], hidden: true })
    expect(chips()).toHaveLength(0)
    expect(container.textContent).toBe('')
  })
})
