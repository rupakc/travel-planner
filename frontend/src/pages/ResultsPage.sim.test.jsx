// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { SimSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

// SIM v2: portable WiFi / pocket routers + Starlink availability render as two
// additive, informational blocks alongside the existing plan cards. Location
// tags are neutral place labels, NOT trust/verification badges.

const base = {
  plans: [
    { provider: 'Airalo', plan_name: 'Airalo eSIM – 5GB / 30 days', price_usd: 13, data_gb: 5, validity_days: 30 },
  ],
  portable_wifi: {
    available: true,
    items: [
      {
        name: 'NINJA WiFi',
        type: 'rental',
        provider_location: 'Narita & Haneda airport counters',
        price_info: '≈¥900/day',
        coverage: 'nationwide 4G/5G',
        device: 'pocket router, up to 10 devices',
        booking_url: null,
        tips: 'reserve online',
        locations: ['Japan'],
        sources: [
          { title: 'NINJA WiFi', url: 'https://ninjawifi.com/en/', publisher: 'NINJA WiFi', as_of: '2026' },
        ],
      },
      {
        name: 'GlocalMe',
        type: 'purchase',
        provider_location: 'Online; ships worldwide',
        price_info: '≈$120 device',
        coverage: '140+ countries',
        device: 'pocket router',
        booking_url: 'https://www.glocalme.com',
        locations: ['Worldwide (140+ countries)'],
        sources: [
          { title: 'GlocalMe', url: 'https://www.glocalme.com/', publisher: 'GlocalMe', as_of: '2026' },
        ],
      },
    ],
    notes: 'Pocket routers share one connection across several devices.',
  },
  starlink: {
    available: true,
    service: 'Roam',
    locations: ['France', 'Germany'],
    notes: 'Starlink Roam is available; needs a dish + subscription.',
    as_of: '2026',
    sources: [
      { title: 'Starlink availability map', url: 'https://www.starlink.com/map', publisher: 'Starlink', as_of: '2026' },
    ],
  },
}

describe('SimSection — portable WiFi + Starlink (SIM v2)', () => {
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

  const render = (data) =>
    act(() => root.render(<SimSection data={data} selections={{}} onSelect={() => {}} />))

  const txt = () => container.textContent

  it('renders the portable WiFi block with provider rows', () => {
    render(base)
    const block = container.querySelector('[data-tid="results.sim.portable-wifi"]')
    expect(block).not.toBeNull()
    expect(block.textContent).toContain('NINJA WiFi')
    expect(block.textContent).toContain('GlocalMe')
    expect(block.textContent).toContain('≈¥900/day')
  })

  it('renders location tags as informational chips (not trust badges)', () => {
    render(base)
    const tagGroups = container.querySelectorAll('[data-tid="results.sim.location-tags"]')
    expect(tagGroups.length).toBeGreaterThan(0)
    const allTags = container.textContent
    expect(allTags).toContain('Japan')
    expect(allTags).toContain('France')
    // Informational labels only — never verification/trust wording.
    expect(container.textContent.toLowerCase()).not.toContain('verified')
  })

  it('only links a booking URL when one is present (never invents one)', () => {
    render(base)
    const block = container.querySelector('[data-tid="results.sim.portable-wifi"]')
    // Booking links are now scoped by their own tid (the block also has source
    // links). GlocalMe has a booking URL; NINJA WiFi (booking_url null) does not.
    const bookLinks = [...block.querySelectorAll('[data-tid="results.sim.portable-wifi-book"]')]
    expect(bookLinks.length).toBe(1)
    expect(bookLinks[0].getAttribute('href')).toBe('https://www.glocalme.com')
  })

  it('renders a clean source link on each portable WiFi card', () => {
    render(base)
    const rows = [...container.querySelectorAll('[data-tid="results.sim.portable-wifi-sources"]')]
    expect(rows.length).toBe(2) // both items carry a source
    const links = [...container.querySelectorAll('[data-tid="results.sim.portable-wifi-source"]')]
    const hrefs = links.map(a => a.getAttribute('href'))
    expect(hrefs).toContain('https://ninjawifi.com/en/')
    // Publisher + as-of is shown as the link text.
    expect(links.some(a => a.textContent.includes('NINJA WiFi') && a.textContent.includes('2026'))).toBe(true)
    for (const a of links) {
      expect(a.getAttribute('rel')).toBe('noopener noreferrer')
      expect(a.getAttribute('target')).toBe('_blank')
    }
  })

  it('does not render a link for an unclean (non-http) source url', () => {
    render({
      ...base,
      portable_wifi: {
        available: true,
        items: [{ name: 'Sketchy WiFi', type: 'rental', locations: ['Nowhere'], sources: [{ title: 'x', url: 'not a url' }] }],
      },
    })
    expect(container.querySelector('[data-tid="results.sim.portable-wifi-sources"]')).toBeNull()
    expect(container.querySelector('[data-tid="results.sim.portable-wifi-source"]')).toBeNull()
  })

  it('renders Starlink sources', () => {
    render(base)
    const row = container.querySelector('[data-tid="results.sim.starlink-sources"]')
    expect(row).not.toBeNull()
    const link = row.querySelector('[data-tid="results.sim.starlink-source"]')
    expect(link.getAttribute('href')).toBe('https://www.starlink.com/map')
  })

  it('portable WiFi +Add pill routes through the getting_around selection', () => {
    const calls = []
    act(() => root.render(<SimSection data={base} selections={{}} onSelect={(kind, payload) => calls.push([kind, payload])} />))
    const pill = container.querySelector('[data-tid="results.sim.portable-wifi-add"]')
    expect(pill).not.toBeNull()
    act(() => pill.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(calls.length).toBe(1)
    expect(calls[0][0]).toBe('getting_around')
    expect(calls[0][1]).toMatchObject({ name: 'NINJA WiFi', type: 'pocket_wifi', scope: 'portable_wifi' })
  })

  it('portable WiFi +Add reflects an existing getting_around selection', () => {
    act(() => root.render(<SimSection data={base} selections={{ getting_around: [{ name: 'NINJA WiFi' }] }} onSelect={() => {}} />))
    const pill = container.querySelector('[data-tid="results.sim.portable-wifi-add"]')
    expect(pill.className).toContain('bg-pink-600') // selected state
  })

  it('Starlink +Add appears only when available === true', () => {
    render(base)
    expect(container.querySelector('[data-tid="results.sim.starlink-add"]')).not.toBeNull()
    render({ ...base, starlink: { ...base.starlink, available: false, locations: [] } })
    expect(container.querySelector('[data-tid="results.sim.starlink-add"]')).toBeNull()
    render({ ...base, starlink: { ...base.starlink, available: null, locations: [] } })
    expect(container.querySelector('[data-tid="results.sim.starlink-add"]')).toBeNull()
  })

  it('Starlink +Add builds a satellite_internet / starlink payload', () => {
    const calls = []
    act(() => root.render(<SimSection data={base} selections={{}} onSelect={(kind, payload) => calls.push([kind, payload])} />))
    const pill = container.querySelector('[data-tid="results.sim.starlink-add"]')
    act(() => pill.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(calls[0][0]).toBe('getting_around')
    expect(calls[0][1]).toMatchObject({ name: 'Starlink Satellite Internet (Roam)', type: 'satellite_internet', scope: 'starlink', booking_url: null })
  })

  it('omits +Add pills when onSelect is absent (display-only caller)', () => {
    act(() => root.render(<SimSection data={base} selections={{}} onSelect={undefined} />))
    expect(container.querySelector('[data-tid="results.sim.portable-wifi-add"]')).toBeNull()
    expect(container.querySelector('[data-tid="results.sim.starlink-add"]')).toBeNull()
  })

  it('renders the Starlink block with service, location tags and as-of year', () => {
    render(base)
    const block = container.querySelector('[data-tid="results.sim.starlink"]')
    expect(block).not.toBeNull()
    expect(block.textContent).toContain('France')
    expect(block.textContent).toContain('Germany')
    expect(block.textContent).toContain('2026') // as-of year always shown
    expect(block.textContent).toContain('dish')
  })

  it('shows Starlink as not-available without location tags', () => {
    render({ ...base, starlink: { available: false, service: 'Roam', locations: [], notes: 'Not yet available.', as_of: '2026' } })
    const block = container.querySelector('[data-tid="results.sim.starlink"]')
    expect(block).not.toBeNull()
    expect(block.querySelector('[data-tid="results.sim.location-tags"]')).toBeNull()
    expect(block.textContent).toContain('2026')
  })

  it('shows Starlink as unconfirmed (null availability, no guessed yes/no)', () => {
    render({ ...base, starlink: { available: null, service: 'Roam', locations: [], notes: 'Coverage could not be confirmed.', as_of: '2026' } })
    const block = container.querySelector('[data-tid="results.sim.starlink"]')
    expect(block).not.toBeNull()
    expect(block.querySelector('[data-tid="results.sim.location-tags"]')).toBeNull()
    expect(block.textContent).toContain('2026')
  })

  it('hides the portable WiFi block when absent or empty, keeping plans', () => {
    render({ plans: base.plans })
    expect(container.querySelector('[data-tid="results.sim.portable-wifi"]')).toBeNull()
    expect(container.querySelector('[data-tid="results.sim.starlink"]')).toBeNull()
    expect(container.textContent).toContain('Airalo')
  })

  it('hides portable WiFi when available:false', () => {
    render({ ...base, portable_wifi: { available: false, items: [], notes: '' } })
    expect(container.querySelector('[data-tid="results.sim.portable-wifi"]')).toBeNull()
  })

  it('renders connectivity blocks even with no SIM plans', () => {
    render({ plans: [], portable_wifi: base.portable_wifi, starlink: base.starlink })
    expect(container.querySelector('[data-tid="results.sim.portable-wifi"]')).not.toBeNull()
    expect(container.querySelector('[data-tid="results.sim.starlink"]')).not.toBeNull()
  })

  it('still renders and selects SIM plans (selections.sim preserved)', () => {
    render(base)
    const addBtn = container.querySelector('[data-tid="results.sim.add"]')
    expect(addBtn).not.toBeNull()
  })

  it('portable WiFi grid is mobile-first (single column, two from md)', () => {
    render(base)
    const block = container.querySelector('[data-tid="results.sim.portable-wifi"]')
    const grid = block.querySelector('.grid')
    expect(grid.className).toContain('grid-cols-1')
    expect(grid.className).toContain('md:grid-cols-2')
    // No nowrap rows that would overflow narrow screens.
    for (const p of block.querySelectorAll('p, div')) {
      expect(p.classList.contains('whitespace-nowrap')).toBe(false)
    }
  })
})
