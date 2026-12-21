// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../../i18n'
import ItemVerifiedBadge, { normaliseItemVerification, numberVerification } from './ItemVerifiedBadge'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const v = (over = {}) => ({
  status: 'verified',
  passed: 2,
  total: 3,
  verifiers: [
    { id: 'link', label: 'Official website reachable', status: 'pass', detail: 'HTTP 200, name on page', url: 'https://museum.example.org/' },
    { id: 'web_search', label: '', status: 'pass', detail: 'Tripadvisor listing matches', url: 'https://www.example.com/listing' },
    { id: 'ai_crosscheck', label: 'AI cross-check', status: 'info', detail: 'Consistent', url: 'javascript:alert(1)' },
  ],
  ...over,
})

describe('ItemVerifiedBadge', () => {
  let container, root
  const render = (ui) => act(() => root.render(ui))
  const button = () => container.querySelector('[data-tid="results.item.verified"]')
  const popover = () => document.body.querySelector('[role="dialog"]')

  beforeEach(async () => {
    await i18n.changeLanguage('en')
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it.each([
    ['verified', 'Verified', 'emerald'],
    ['partial', 'Partly verified', 'amber'],
    ['unverified', 'Unverified', 'gray'],
    ['conflict', 'Check details', 'rose'],
  ])('renders the %s chip', (status, text, colour) => {
    render(<ItemVerifiedBadge verification={v({ status })} />)
    expect(button().textContent).toBe(text)
    expect(button().className).toContain(`text-${colour}-`)
    expect(button().getAttribute('data-status')).toBe(status)
  })

  it.each([[undefined], [null], ['verified'], [[]], [{ status: 'bogus' }]])('renders nothing for %p (older backend)', (bad) => {
    render(<ItemVerifiedBadge verification={bad} />)
    expect(container.innerHTML).toBe('')
  })

  it('shows a spinner chip while pending', () => {
    render(<ItemVerifiedBadge verification={{ status: 'unverified', pending: true }} />)
    expect(button().textContent).toBe('Checking…')
    expect(button().getAttribute('data-status')).toBe('pending')
  })

  it('opens an accessible popover listing every verifier, http(s) links only', () => {
    render(<ItemVerifiedBadge verification={v()} subject="City Museum" />)
    expect(button().getAttribute('aria-label')).toContain('City Museum')
    expect(button().getAttribute('aria-label')).toContain('2 of 3 checks passed')
    expect(popover()).toBeNull()
    act(() => button().click())
    const dlg = popover()
    expect(dlg).not.toBeNull()
    expect(button().getAttribute('aria-expanded')).toBe('true')
    expect(dlg.textContent).toContain('How we checked this · 2 of 3 checks passed')
    expect(dlg.textContent).toContain('Official website reachable')
    expect(dlg.textContent).toContain('Independent web search') // label fallback by id
    expect(dlg.textContent).toContain('AI cross-check')
    const links = [...dlg.querySelectorAll('a')].map((a) => a.getAttribute('href'))
    expect(links).toEqual(['https://museum.example.org/', 'https://www.example.com/listing'])
    expect(dlg.className).toContain('z-[110]') // above the detail modal (z-[100]) and chrome
  })

  it('Escape closes the popover and returns focus to the chip', () => {
    render(<ItemVerifiedBadge verification={v()} />)
    act(() => button().click())
    act(() => popover().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('says exactly what a flight check covers (estimate vs live fare)', () => {
    render(<ItemVerifiedBadge verification={v()} kind="flight" />)
    act(() => button().click())
    expect(popover().textContent).toContain('route and airline exist')
    expect(popover().textContent).toContain('estimate')
    act(() => button().click())
    render(<ItemVerifiedBadge verification={v()} kind="flight" liveFare />)
    act(() => button().click())
    expect(popover().textContent).toContain('live fare')
  })

  it('click on the chip never bubbles to the card (no accidental select)', () => {
    let clicks = 0
    render(<div onClick={() => { clicks += 1 }}><ItemVerifiedBadge verification={v()} /></div>)
    act(() => button().click())
    expect(clicks).toBe(0)
  })

  it('icon variant has an accessible name and no visible text', () => {
    render(<ItemVerifiedBadge verification={v()} variant="icon" subject="Police 110" />)
    expect(button().textContent).toBe('')
    expect(button().getAttribute('aria-label')).toMatch(/^Police 110, Verified/)
  })
})

describe('normaliseItemVerification / numberVerification', () => {
  it('derives counts from verifiers when missing', () => {
    const n = normaliseItemVerification({ status: 'partial', verifiers: [{ status: 'pass' }, { status: 'fail' }, { status: 'info' }] })
    expect(n).toMatchObject({ status: 'partial', passed: 1, total: 2 })
  })

  it('turns per-number checks into a status', () => {
    expect(numberVerification(null)).toBeNull()
    expect(numberVerification([])).toBeNull()
    expect(numberVerification([{ source: 'gov.example', ok: true }, { label: 'Reference', status: 'pass' }]).status).toBe('verified')
    expect(numberVerification([{ status: 'pass' }]).status).toBe('partial')
    expect(numberVerification([{ status: 'pass' }, { status: 'fail' }]).status).toBe('conflict')
    expect(numberVerification({ status: 'verified', checks: [{ status: 'pass' }] }).status).toBe('verified')
  })
})
