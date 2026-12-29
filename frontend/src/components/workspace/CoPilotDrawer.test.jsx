// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

const streamCoPilot = vi.fn(() => () => {})
vi.mock('../../utils/coPilotStream', () => ({ streamCoPilot: (...a) => streamCoPilot(...a) }))

import CoPilotDrawer from './CoPilotDrawer'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const RESULTS = { weather: { summary: 'warm' }, hotels: { results: [{ name: 'Hotel A' }] } }
const SEARCH = { destination: 'Tokyo', departure_date: '2026-12-16', return_date: '2026-12-20' }

describe('CoPilotDrawer', () => {
  let container, root
  const render = (props) => act(() => root.render(
    <CoPilotDrawer isOpen token="t" searchData={SEARCH} selections={{}} results={RESULTS} onClose={() => {}} {...props} />
  ))
  const q = (tid) => document.body.querySelector(`[data-tid="${tid}"]`)
  beforeEach(() => { streamCoPilot.mockClear(); container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('renders nothing when closed', () => {
    render({ isOpen: false })
    expect(q('workspace.copilot')).toBeNull()
  })

  it('shows quick-action prompts when the conversation is empty', () => {
    render({})
    expect(q('workspace.copilot')).toBeTruthy()
    expect(q('workspace.copilot.quick-lighter')).toBeTruthy()
    expect(q('workspace.copilot.quick-food')).toBeTruthy()
  })

  it('a quick action sends the prompt with the live results as context', () => {
    render({})
    act(() => q('workspace.copilot.quick-rain').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(streamCoPilot).toHaveBeenCalledTimes(1)
    const [args] = streamCoPilot.mock.calls[0]
    expect(args.searchResults).toEqual(RESULTS)
    expect(args.sessionContext.destination).toBe('Tokyo')
    expect(args.messages[args.messages.length - 1]).toEqual({ role: 'user', content: 'page.copilot.quick.rain' })
    // user bubble is shown
    expect(document.body.textContent).toContain('page.copilot.quick.rain')
  })

  it('streams assistant deltas into a bubble and finishes', () => {
    render({})
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [, handlers] = streamCoPilot.mock.calls[0]
    act(() => { handlers.onDelta('Try ', false); handlers.onDelta('ramen.', false) })
    expect(document.body.textContent).toContain('Try ramen.')
    expect(document.body.textContent).toContain('▋') // streaming cursor while in flight
    act(() => handlers.onDone())
    expect(document.body.textContent).not.toContain('▋') // cursor cleared when done
    expect(document.body.textContent).toContain('Try ramen.')
  })

  it('surfaces a stream error in the transcript', () => {
    render({})
    act(() => q('workspace.copilot.quick-hidden').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [, handlers] = streamCoPilot.mock.calls[0]
    act(() => handlers.onError(new Error('AI limit reached')))
    expect(document.body.textContent).toContain('AI limit reached')
  })

  it('auto-sends a seeded prompt when opened and calls onSeedConsumed', () => {
    const onSeedConsumed = vi.fn()
    render({ seed: { prompt: 'Why is Castle here?', nonce: 1 }, onSeedConsumed })
    expect(streamCoPilot).toHaveBeenCalledTimes(1)
    expect(streamCoPilot.mock.calls[0][0].messages.at(-1)).toEqual({ role: 'user', content: 'Why is Castle here?' })
    expect(onSeedConsumed).toHaveBeenCalled()
    expect(document.body.textContent).toContain('Why is Castle here?')
  })

  it('does not re-send the same seed on re-render (nonce guard)', () => {
    const seed = { prompt: 'Swap Castle', nonce: 7 }
    render({ seed })
    expect(streamCoPilot).toHaveBeenCalledTimes(1)
    render({ seed }) // same nonce again
    expect(streamCoPilot).toHaveBeenCalledTimes(1)
  })

  it('sends page_context and client_capabilities (co-pilot v2)', () => {
    render({})
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [args] = streamCoPilot.mock.calls[0]
    expect(args.clientCapabilities).toEqual({ tools: true, confirm: true, chips_v2: true })
    expect(args.pageContext.surface).toBe('drawer')
    expect(args.pageContext.search_criteria.destination).toBe('Tokyo')
  })

  it('renders typed chips and round-trips an action chip', () => {
    render({})
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [, handlers] = streamCoPilot.mock.calls[0]
    act(() => { handlers.onDelta('Added.', false) })
    act(() => handlers.onEvent({ type: 'chips', chips: [
      { id: 'a1', kind: 'action', label: 'Open My Plan', tool: 'list_my_plan', args: {}, confirm: false },
    ] }))
    act(() => handlers.onDone())
    const chip = q('copilot.chip-action')
    expect(chip).toBeTruthy()
    streamCoPilot.mockClear()
    act(() => chip.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(streamCoPilot).toHaveBeenCalledTimes(1)
    expect(streamCoPilot.mock.calls[0][0].action).toEqual({ tool: 'list_my_plan', args: {}, confirm_token: undefined })
  })

  it('applies a confirmed plan_action to My Plan via onPlanAction', () => {
    const onPlanAction = vi.fn()
    render({ onPlanAction })
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [, handlers] = streamCoPilot.mock.calls[0]
    const ev = { type: 'plan_action', action: 'set', field: 'hotel', data: { name: 'Hotel A' } }
    act(() => handlers.onEvent(ev))
    expect(onPlanAction).toHaveBeenCalledWith(ev)
  })

  it('shows a gentle hint when a plan_action arrives with no plan to write (no onPlanAction)', () => {
    render({}) // no onPlanAction → surface with no live plan
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [, handlers] = streamCoPilot.mock.calls[0]
    act(() => { handlers.onDelta('Added it.', false) })
    act(() => handlers.onEvent({ type: 'plan_action', action: 'set', field: 'hotel', data: { name: 'Hotel A' } }))
    act(() => handlers.onDone())
    expect(q('workspace.copilot.plan-unsaved')).toBeTruthy()
    expect(document.body.textContent).toContain('page.copilot.planElsewhere')
  })

  it('sends active_section and trip in page_context (co-pilot v2 context)', () => {
    render({ activeSection: 'hotels' })
    act(() => q('workspace.copilot.quick-food').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const [args] = streamCoPilot.mock.calls[0]
    expect(args.pageContext.active_section).toBe('hotels')
    expect(args.pageContext.trip).toEqual({ title: 'Tokyo' })
  })

  it('close button calls onClose', () => {
    const onClose = vi.fn()
    render({ onClose })
    act(() => q('workspace.copilot.close').dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onClose).toHaveBeenCalled()
  })

  it('shows the full-chat link only when onExpand is provided', () => {
    render({})
    expect(q('workspace.copilot.expand')).toBeNull()
    act(() => root.render(
      <CoPilotDrawer isOpen token="t" searchData={SEARCH} selections={{}} results={RESULTS} onClose={() => {}} onExpand={() => {}} />
    ))
    expect(q('workspace.copilot.expand')).toBeTruthy()
  })
})
