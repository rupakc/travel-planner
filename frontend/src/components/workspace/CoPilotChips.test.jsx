// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

import CoPilotChips from './CoPilotChips'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('CoPilotChips', () => {
  let container, root
  const render = (props) => act(() => root.render(<CoPilotChips {...props} />))
  const q = (tid) => document.body.querySelector(`[data-tid="${tid}"]`)
  const all = (tid) => [...document.body.querySelectorAll(`[data-tid="${tid}"]`)]
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('renders nothing with no chips', () => {
    render({ chips: [] })
    expect(q('copilot.chips')).toBeNull()
  })

  it('a question chip sends its prompt', () => {
    const onQuestion = vi.fn()
    render({ chips: [{ id: 'c1', kind: 'question', label: 'Best areas?', prompt: 'Best areas to stay in Tokyo?' }], onQuestion })
    act(() => q('copilot.chip-question').click())
    expect(onQuestion).toHaveBeenCalledWith('Best areas to stay in Tokyo?')
  })

  it('a read-only action chip invokes immediately (no confirm)', () => {
    const onAction = vi.fn()
    const chip = { id: 'c2', kind: 'action', label: 'Open My Plan', tool: 'list_my_plan', args: {}, confirm: false }
    render({ chips: [chip], onAction })
    act(() => q('copilot.chip-action').click())
    expect(onAction).toHaveBeenCalledWith(chip)
    expect(q('copilot.chip-confirm')).toBeNull()
  })

  it('a confirm action chip shows a two-step confirm then round-trips with the token', () => {
    const onAction = vi.fn()
    const chip = {
      id: 'c3', kind: 'action', label: 'Add cheapest flight', tool: 'add_to_plan',
      args: { ref: 'F1' }, confirm: true, confirm_text: 'Add ANA — $820 to your plan?',
      confirm_token: 'tok-123',
    }
    render({ chips: [chip], onAction })
    // First tap: no action yet, a confirm panel appears.
    act(() => q('copilot.chip-action').click())
    expect(onAction).not.toHaveBeenCalled()
    const panel = q('copilot.chip-confirm')
    expect(panel).toBeTruthy()
    expect(panel.textContent).toContain('Add ANA — $820 to your plan?')
    // Confirm: now the action round-trips, carrying the confirm_token.
    act(() => q('copilot.confirm-yes').click())
    expect(onAction).toHaveBeenCalledWith(chip)
    expect(onAction.mock.calls[0][0].confirm_token).toBe('tok-123')
  })

  it('cancel dismisses the confirm without acting', () => {
    const onAction = vi.fn()
    const chip = { id: 'c4', kind: 'action', label: 'Delete plan', tool: 'delete_plan', args: {}, confirm: true, confirm_text: 'Delete?' }
    render({ chips: [chip], onAction })
    act(() => q('copilot.chip-action').click())
    act(() => q('copilot.confirm-no').click())
    expect(onAction).not.toHaveBeenCalled()
    expect(q('copilot.chip-confirm')).toBeNull()
  })

  it('does not use any verification-badge styling (chips are not a trust signal)', () => {
    render({ chips: [{ id: 'c5', kind: 'question', label: 'Hi', prompt: 'Hi' }] })
    const root = q('copilot.chips')
    expect(root.innerHTML).not.toMatch(/verif/i)
    // sanity: the question/action tids are the only chip markers
    expect(all('copilot.chip-question').length).toBe(1)
  })
})
