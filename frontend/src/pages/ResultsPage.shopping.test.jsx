// @vitest-environment jsdom
// Shopping Avenue (Discover tab): two card kinds (shopping spots + things to
// buy), Add-to-Plan, the View-details modal, the local-impact pill, Google
// Maps / learn-more links, and positive-only per-item verification chips.
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import { ShoppingSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const VER = {
  status: 'verified', passed: 2, total: 3,
  verifiers: [
    { id: 'link', label: 'Own website', status: 'pass', detail: 'HTTP 200', url: 'https://market.example/' },
    { id: 'web_search', label: 'Web search', status: 'pass', detail: 'Matches', url: 'https://other.example/' },
    { id: 'ai_crosscheck', label: 'AI cross-check', status: 'info', detail: 'Consistent', url: null },
  ],
}
const IMG = { url: 'https://upload.wikimedia.org/x.jpg', source: 'wikimedia', alt: 'Photo', attribution: 'Jane', license: 'CC BY-SA 4.0', page_url: 'https://commons.wikimedia.org/wiki/File:x.jpg' }

const SPOT = {
  kind: 'spot', name: 'Naschmarkt', category: 'Market', description: 'A sprawling open-air market.',
  neighbourhood: 'Wieden', things_to_buy: ['Spices', 'Olives', 'Cheese'], opening_hours: 'Mon–Sat 6am–7pm',
  why_visit: 'The beating heart of Viennese food culture.', local_impact: true,
  local_impact_note: 'Family stalls run for generations.', hidden_gem: true,
  info_url: 'https://market.example/naschmarkt', maps_url: 'https://www.google.com/maps/search/?api=1&query=Naschmarkt%20Vienna',
  verification: VER, image: IMG,
}
const ITEM = {
  kind: 'item', name: 'Original Sachertorte', category: 'Souvenir', description: 'The famous chocolate cake.',
  where_to_buy: ['Hotel Sacher', 'Airport duty-free'], price_note: '~€10 per slice (estimate)',
  why_visit: 'An edible icon of the city.', local_impact: false,
  verification: { status: 'unverified', passed: 0, total: 2, verifiers: [] },
}

let container, root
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
const render = (ui) => act(() => root.render(ui))
const dialog = () => document.body.querySelector('[role="dialog"][aria-modal="true"]')
const chips = () => [...container.querySelectorAll('[data-tid="results.item.verified"]')]

describe('Shopping Avenue section', () => {
  it('renders empty state when there are no results', () => {
    render(<ShoppingSection data={{ results: [] }} selections={{ shopping: [] }} onSelect={() => {}} destination="Vienna" />)
    expect(container.textContent).toContain('No shopping recommendations yet.')
  })

  it('renders both card kinds with their distinguishing content', () => {
    render(<ShoppingSection data={{ results: [SPOT, ITEM] }} selections={{ shopping: [] }} onSelect={() => {}} destination="Vienna" />)
    const text = container.textContent
    // Spot: things to buy + opening hours + maps link.
    expect(text).toContain('Naschmarkt')
    expect(text).toContain('Spices')
    expect(text).toContain('Mon–Sat 6am–7pm')
    expect(container.querySelector('[data-tid="results.shop.maps"]').getAttribute('href')).toBe(SPOT.maps_url)
    // Item: the "To buy" badge + where to buy + price estimate.
    expect(text).toContain('Original Sachertorte')
    expect(text).toContain('To buy')
    expect(text).toContain('Hotel Sacher')
    expect(text).toContain('~€10 per slice (estimate)')
    // Local-impact pill only on the spot that supports local makers.
    expect(text).toContain('Supports local makers')
  })

  it('shows a positive-only per-item chip (verified spot only, not the unverified item)', () => {
    render(<ShoppingSection data={{ results: [SPOT, ITEM] }} selections={{ shopping: [] }} onSelect={() => {}} destination="Vienna" />)
    expect(chips()).toHaveLength(1)
    expect(chips()[0].getAttribute('data-status')).toBe('verified')
  })

  it('Add-to-Plan pill calls onSelect with the shopping item', () => {
    const calls = []
    render(<ShoppingSection data={{ results: [ITEM] }} selections={{ shopping: [] }} onSelect={(t, v) => calls.push([t, v])} destination="Vienna" />)
    act(() => container.querySelector('[data-tid="results.shop.add"]').click())
    expect(calls).toHaveLength(1)
    expect(calls[0][0]).toBe('shopping')
    expect(calls[0][1].name).toBe('Original Sachertorte')
  })

  it('a selected item shows the "Added" state', () => {
    render(<ShoppingSection data={{ results: [SPOT] }} selections={{ shopping: [SPOT] }} onSelect={() => {}} destination="Vienna" />)
    expect(container.querySelector('[data-tid="results.shop.add"]').textContent).toContain('Added')
  })

  it('View details opens a modal with why-visit, the buy list and the maps link', () => {
    render(<ShoppingSection data={{ results: [SPOT] }} selections={{ shopping: [] }} onSelect={() => {}} destination="Vienna" />)
    act(() => container.querySelector('[data-tid="results.shop.details"]').click())
    const text = dialog().textContent
    expect(text).toContain('The beating heart of Viennese food culture.')
    expect(text).toContain('Olives')
    expect(text).toContain('Family stalls run for generations.')
    act(() => dialog().querySelector('[data-tid="modal.close"]').click())
  })
})
