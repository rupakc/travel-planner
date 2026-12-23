// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import VerificationBadge, { VerificationConflictBanner, FoundOnlineBadge } from './VerificationBadge'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const v = (over = {}) => ({
  level: 'verified',
  label: 'Verified',
  summary: 'Matches our reference table.',
  checks: [
    { label: 'Matches our reference table', status: 'pass', detail: 'Same visa type', url: 'https://example.gov/visa' },
    { label: 'Prices are estimates', status: 'info', detail: 'AI estimates', url: null },
    { label: 'Official source differs', status: 'fail', detail: 'Check it', url: 'javascript:alert(1)' },
  ],
  items_verified: null,
  items_total: null,
  pending: false,
  rules: 2,
  ...over,
})

describe('VerificationBadge', () => {
  let container, root
  const render = (ui) => act(() => root.render(ui))
  const button = () => container.querySelector('button')
  const popover = () => document.body.querySelector('[role="dialog"]')
  const key = (target, k, init = {}) => act(() => {
    target.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init }))
  })

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders the verified chip (emerald)', () => {
    render(<VerificationBadge verification={v({ level: 'verified', label: 'Verified' })} />)
    expect(button().textContent).toBe('Verified')
    expect(button().className).toContain('text-emerald-')
  })

  it('renders an official chip with an "as of" date (teal), not the generic label', () => {
    render(<VerificationBadge verification={v({ level: 'verified', authority: 'official', as_of: '2026-11-02' })} />)
    expect(button().className).toContain('text-teal-')
    expect(button().textContent).toContain('Official')
    expect(button().textContent).toContain('2026')
  })

  // Positive-only: everything but Verified and Official shows NO chip at all,
  // so a header stays calm and an absent chip never reads as "bad".
  it.each([
    ['partial', { level: 'partial', label: 'Partly verified' }],
    ['one named source', { level: 'partial', basis: 'source' }],
    ['our reference table', { level: 'partial', basis: 'reference' }],
    ['unverified', { level: 'unverified', label: 'Not confirmed' }],
    ['conflict', { level: 'conflict', label: 'Sources disagree' }],
    ['pending', { level: 'unverified', pending: true }],
    ['pending while verifying', { level: 'verified', label: 'Verified', pending: true }],
    ['pending official', { level: 'verified', authority: 'official', pending: true }],
    // judged by the old rules ("verified" on one source or on AI text)
    ['a result saved before the honest rules', { rules: undefined, confidence: 1 }],
    ['an official claim saved before them', { rules: undefined, authority: 'official' }],
  ])('renders no chip for %s', (_name, over) => {
    render(<VerificationBadge verification={v(over)} />)
    expect(container.innerHTML).toBe('')
  })

  it('never prints a score, on the chip or in the details', () => {
    render(<VerificationBadge verification={v({ confidence: 0.72 })} />)
    expect(button().textContent).toBe('Verified')
    act(() => button().click())
    expect(popover().textContent).not.toMatch(/0\.72|confidence/i)
  })

  it('renders nothing without verification', () => {
    render(<VerificationBadge verification={undefined} />)
    expect(container.innerHTML).toBe('')
    render(<VerificationBadge verification={null} />)
    expect(container.innerHTML).toBe('')
  })

  it('opens on click with accessible wiring and lists every check with its status', () => {
    render(<VerificationBadge verification={v({ items_verified: 2, items_total: 5 })} />)
    expect(button().getAttribute('aria-expanded')).toBe('false')
    expect(popover()).toBeNull()
    act(() => button().click())
    expect(button().getAttribute('aria-expanded')).toBe('true')
    expect(button().getAttribute('aria-controls')).toBe(popover().id)
    const text = popover().textContent
    expect(text).toContain('Matches our reference table')
    expect(text).toContain('Prices are estimates')
    expect(text).toContain('Passed')
    expect(text).toContain('Note')
    expect(text).toContain('Failed')
    // counts live in the check details; no generic "X of Y items" line
    expect(text).not.toContain('items found online')
    expect(text).not.toContain('2 of 5')
    expect(document.activeElement).toBe(popover())
  })

  it('links only http(s) sources', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    const links = [...popover().querySelectorAll('a')]
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('https://example.gov/visa')
    expect(links[0].getAttribute('rel')).toContain('noopener')
  })

  it('closes on Escape and returns focus to the chip', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    key(popover(), 'Escape')
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('closes on an outside press and on a second click of the chip', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    act(() => { document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })) })
    expect(popover()).toBeNull()
    act(() => button().click())
    act(() => button().click())
    expect(popover()).toBeNull()
  })

  it('Tab from the dialog moves to the first link and keeps it open; Shift+Tab from it closes', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    key(popover(), 'Tab')
    expect(popover()).not.toBeNull()
    const link = popover().querySelector('a')
    // jsdom has no sequential focus navigation, so an unprevented Tab is the browser's move to the link
    const ev = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    act(() => { popover().dispatchEvent(ev) })
    expect(ev.defaultPrevented).toBe(false)
    link.focus()
    key(link, 'Tab', { shiftKey: true })
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('Shift+Tab from the dialog container itself closes it and returns focus to the chip', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    expect(document.activeElement).toBe(popover())
    const ev = new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true, cancelable: true })
    act(() => { popover().dispatchEvent(ev) })
    expect(ev.defaultPrevented).toBe(true)
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('tabbing past the last link closes it and returns focus to the chip', () => {
    render(<VerificationBadge verification={v()} />)
    act(() => button().click())
    popover().querySelector('a').focus()
    key(popover().querySelector('a'), 'Tab')
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('does not toggle a parent click handler', () => {
    let clicks = 0
    render(<div onClick={() => { clicks += 1 }}><VerificationBadge verification={v()} /></div>)
    act(() => button().click())
    expect(clicks).toBe(0)
  })

  it('survives a malformed checks field', () => {
    render(<VerificationBadge verification={v({ checks: null })} />)
    act(() => button().click())
    expect(popover().textContent).toContain('Matches our reference table.')
  })
})

describe('VerificationConflictBanner / FoundOnlineBadge', () => {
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

  it('banner shows the summary and the official link only for conflicts', () => {
    const conflict = v({
      level: 'conflict',
      label: 'Sources disagree',
      summary: 'AI says e-visa; our reference table says visa-free. Check the official site.',
      checks: [{ label: 'Official', status: 'fail', detail: '', url: 'https://official.gov/x' }],
    })
    act(() => root.render(<VerificationConflictBanner verification={conflict} />))
    expect(container.textContent).toContain('AI says e-visa')
    expect(container.querySelector('a').getAttribute('href')).toBe('https://official.gov/x')
    expect(container.querySelector('[role="alert"]')).toBeNull()
    expect(container.querySelector('[role="status"]').className).toContain('rose')
    act(() => root.render(<VerificationConflictBanner verification={v()} />))
    expect(container.innerHTML).toBe('')
  })

  it('found-online badge only when link_verified is exactly true', () => {
    act(() => root.render(<FoundOnlineBadge item={{ link_verified: true }} />))
    expect(container.textContent).toContain('Found online')
    expect(container.querySelector('span').className).toContain('emerald')
    for (const item of [{ link_verified: false }, {}, { link_verified: 'yes' }, null]) {
      act(() => root.render(<FoundOnlineBadge item={item} />))
      expect(container.innerHTML).toBe('')
    }
  })
})
