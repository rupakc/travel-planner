// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import VotePills from './VotePills'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let container, root
beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
afterEach(() => { act(() => root.unmount()); container.remove() })

const render = (props) => act(() => root.render(<VotePills {...props} />))
const up = () => container.querySelector('[data-tid="plan.vote-up"]')
const down = () => container.querySelector('[data-tid="plan.vote-down"]')

describe('VotePills', () => {
  it('shows the up and down counts', () => {
    render({ tally: { up: 3, down: 1 }, mine: 0, onVote: () => {}, label: 'x' })
    expect(up().textContent).toContain('3')
    expect(down().textContent).toContain('1')
  })

  it('casts an up vote with the item label', () => {
    const onVote = vi.fn()
    render({ tally: { up: 0, down: 0 }, mine: 0, onVote, label: 'Sushi tour' })
    act(() => up().dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onVote).toHaveBeenCalledWith(1, 'Sushi tour')
  })

  it('clears the vote when the already-active arrow is clicked', () => {
    const onVote = vi.fn()
    render({ tally: { up: 1, down: 0 }, mine: 1, onVote, label: 'x' })
    act(() => up().dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onVote).toHaveBeenCalledWith(0, 'x')
  })

  it('marks the active direction pressed', () => {
    render({ tally: { up: 1, down: 0 }, mine: 1, onVote: () => {}, label: 'x' })
    expect(up().getAttribute('aria-pressed')).toBe('true')
    expect(down().getAttribute('aria-pressed')).toBe('false')
  })
})
