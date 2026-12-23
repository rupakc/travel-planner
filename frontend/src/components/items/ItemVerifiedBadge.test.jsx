// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../../i18n'
import ItemVerifiedBadge, { normaliseItemVerification, numberVerification, itemSignal } from './ItemVerifiedBadge'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const verifiers = [
  { id: 'link', label: 'Official website reachable', status: 'pass', detail: 'HTTP 200, name on page', url: 'https://museum.example.org/' },
  { id: 'web_search', label: '', status: 'pass', detail: 'Tripadvisor listing matches', url: 'https://www.example.com/listing' },
  { id: 'ai_crosscheck', label: 'AI cross-check', status: 'info', detail: 'Consistent', url: 'javascript:alert(1)' },
]
const verifiedItem = (over = {}) => ({ name: 'City Museum', verification: { status: 'verified', passed: 2, total: 3, verifiers }, ...over })

describe('ItemVerifiedBadge (positive-only)', () => {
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

  it('shows an emerald Verified chip for a verified item', () => {
    render(<ItemVerifiedBadge item={verifiedItem()} kind="activity" />)
    expect(button().textContent).toBe('Verified')
    expect(button().className).toContain('text-emerald-')
    expect(button().getAttribute('data-status')).toBe('verified')
  })

  it('shows a teal Official chip when an official source verified the item', () => {
    render(<ItemVerifiedBadge item={verifiedItem({ verification: { status: 'verified', passed: 2, total: 2, authority: 'official', verifiers } })} kind="place" />)
    expect(button().textContent).toBe('Official')
    expect(button().className).toContain('text-teal-')
    expect(button().getAttribute('data-status')).toBe('official')
  })

  it('shows Official when a verifier id is official_source even without an authority flag', () => {
    const item = { name: 'Embassy', verification: { status: 'verified', passed: 2, total: 2, verifiers: [
      { id: 'official_source', status: 'pass', detail: 'gov.example names it', url: 'https://x.gov' },
      { id: 'web_search', status: 'pass', detail: 'match', url: 'https://y.example' },
    ] } }
    render(<ItemVerifiedBadge item={item} kind="activity" />)
    expect(button().getAttribute('data-status')).toBe('official')
  })

  it('shows a Live fare chip for a flight with a live fare (even if not fully verified)', () => {
    render(<ItemVerifiedBadge item={{ live_fare: true, verification: { status: 'unverified', verifiers: [] } }} kind="flight" />)
    expect(button().textContent).toBe('Live fare')
    expect(button().getAttribute('data-status')).toBe('live')
  })

  it('shows a Found online chip for a link_verified item with no multi-verifier status (hotels)', () => {
    render(<ItemVerifiedBadge item={{ link_verified: true }} kind="hotel" />)
    expect(button().textContent).toBe('Found online')
    expect(button().getAttribute('data-status')).toBe('found')
  })

  it.each([
    ['partial', { verification: { status: 'partial', passed: 1, total: 2, verifiers } }],
    ['unverified', { verification: { status: 'unverified', verifiers: [] } }],
    ['conflict', { verification: { status: 'conflict', verifiers } }],
    ['pending', { verification: { status: 'unverified', pending: true } }],
    ['no verification', {}],
    ['null item', null],
    ['non-flight stray live_fare', { live_fare: true }],
  ])('renders NOTHING for %s', (_label, item) => {
    render(<ItemVerifiedBadge item={item} kind="activity" />)
    expect(container.innerHTML).toBe('')
  })

  it('opens an accessible popover listing every verifier, http(s) links only', () => {
    render(<ItemVerifiedBadge item={verifiedItem()} kind="activity" subject="City Museum" />)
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
    const links = [...dlg.querySelectorAll('a')].map((a) => a.getAttribute('href'))
    expect(links).toEqual(['https://museum.example.org/', 'https://www.example.com/listing'])
    expect(dlg.className).toContain('z-[110]') // above the detail modal (z-[100]) and chrome
  })

  it('Escape closes the popover and returns focus to the chip', () => {
    render(<ItemVerifiedBadge item={verifiedItem()} kind="activity" />)
    act(() => button().click())
    act(() => popover().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    expect(popover()).toBeNull()
    expect(document.activeElement).toBe(button())
  })

  it('a verified flight popover says the fare is a live fare', () => {
    render(<ItemVerifiedBadge item={verifiedItem({ live_fare: true })} kind="flight" />)
    act(() => button().click())
    expect(popover().textContent).toContain('live fare')
  })

  it('a Live fare popover explains the live price', () => {
    render(<ItemVerifiedBadge item={{ live_fare: true }} kind="flight" />)
    act(() => button().click())
    expect(popover().textContent).toContain('live fare')
  })

  it('click on the chip never bubbles to the card (no accidental select)', () => {
    let clicks = 0
    render(<div onClick={() => { clicks += 1 }}><ItemVerifiedBadge item={verifiedItem()} kind="activity" /></div>)
    act(() => button().click())
    expect(clicks).toBe(0)
  })

  it('icon variant has an accessible name and no visible text', () => {
    render(<ItemVerifiedBadge item={verifiedItem()} kind="activity" variant="icon" subject="City Museum" />)
    expect(button().textContent).toBe('')
    expect(button().getAttribute('aria-label')).toMatch(/^City Museum, Verified/)
  })
})

describe('itemSignal', () => {
  it('prefers verified over found/live and marks official', () => {
    expect(itemSignal({ verification: { status: 'verified', verifiers: [] } }, 'activity').tier).toBe('verified')
    expect(itemSignal({ verification: { status: 'verified', authority: 'official', verifiers: [] } }, 'place').tier).toBe('official')
    expect(itemSignal({ live_fare: true }, 'flight').tier).toBe('live')
    expect(itemSignal({ link_verified: true }, 'hotel').tier).toBe('found')
    expect(itemSignal({ verification: { status: 'partial', verifiers: [] } }, 'activity')).toBeNull()
    expect(itemSignal(null, 'activity')).toBeNull()
  })
})

describe('normaliseItemVerification / numberVerification', () => {
  it('derives counts from verifiers when missing', () => {
    const n = normaliseItemVerification({ status: 'partial', verifiers: [{ status: 'pass' }, { status: 'fail' }, { status: 'info' }] })
    expect(n).toMatchObject({ status: 'partial', passed: 1, total: 2 })
  })

  it('flags authority from an official_source verifier', () => {
    const n = normaliseItemVerification({ status: 'verified', verifiers: [{ id: 'official_source', status: 'pass' }] })
    expect(n.authority).toBe(true)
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
