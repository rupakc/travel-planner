// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import '../../i18n'
import ItemHero, { ItemHero as NamedItemHero } from './ItemHero'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const WIKI = {
  name: 'Eiffel Tower',
  image: {
    url: 'https://upload.wikimedia.org/eiffel.jpg', source: 'wikimedia', alt: 'The Eiffel Tower at dusk',
    attribution: 'Jane Doe', license: 'CC BY-SA 4.0', page_url: 'https://commons.wikimedia.org/wiki/File:Eiffel.jpg',
  },
}

describe('ItemHero', () => {
  let container, root
  const render = (props) => act(() => root.render(<ItemHero {...props} />))
  const q = (sel) => container.querySelector(sel)

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('has a default and a named export', () => {
    expect(NamedItemHero).toBe(ItemHero)
  })

  it('renders a real image lazily with alt, skeleton and credit', () => {
    render({ item: WIKI, category: 'places_to_see', destination: 'Paris' })
    const img = q('img')
    expect(img.getAttribute('src')).toBe('https://upload.wikimedia.org/eiffel.jpg')
    expect(img.getAttribute('loading')).toBe('lazy')
    expect(img.getAttribute('decoding')).toBe('async')
    expect(img.getAttribute('alt')).toBe('The Eiffel Tower at dusk')
    expect(q('[data-testid="item-hero"]').className).toContain('aspect-[16/9]')
    expect(q('[data-testid="item-hero-skeleton"]')).not.toBeNull()
    const credit = q('[data-testid="item-hero-credit"]')
    expect(credit.tagName).toBe('A')
    expect(credit.getAttribute('href')).toBe('https://commons.wikimedia.org/wiki/File:Eiffel.jpg')
    expect(credit.getAttribute('rel')).toBe('noopener noreferrer')
    expect(credit.textContent).toContain('Jane Doe · CC BY-SA 4.0')
    expect(q('[data-testid="item-hero-illustration"]')).toBeNull()
    act(() => { img.dispatchEvent(new Event('load')) })
    expect(q('[data-testid="item-hero-skeleton"]')).toBeNull()
    expect(q('img').className).toContain('opacity-100')
  })

  it('uses the item name as alt and shows no credit without attribution', () => {
    render({ item: { name: 'Hotel Lutetia', image: { url: 'https://x.org/a.jpg', source: 'og' } }, category: 'hotels' })
    expect(q('img').getAttribute('alt')).toBe('Hotel Lutetia')
    expect(q('[data-testid="item-hero-credit"]')).toBeNull()
  })

  it('shows a plain credit (no link) without a safe page_url', () => {
    render({ item: { name: 'X', image: { url: 'https://x.org/a.jpg', license: 'CC0', page_url: 'javascript:x' } }, category: 'place' })
    const credit = q('[data-testid="item-hero-credit"]')
    expect(credit.tagName).toBe('SPAN')
    expect(credit.textContent).toContain('Photo: CC0')
  })

  it('modal size uses 21:9 and loads eagerly', () => {
    render({ item: WIKI, category: 'place', size: 'modal' })
    expect(q('[data-testid="item-hero"]').className).toContain('aspect-[21/9]')
    expect(q('img').getAttribute('loading')).toBe('eager')
  })

  it('falls back to the illustration when the image fails to load', () => {
    render({ item: WIKI, category: 'place', destination: 'Paris' })
    act(() => { q('img').dispatchEvent(new Event('error')) })
    expect(q('img')).toBeNull()
    expect(q('[data-testid="item-hero-illustration"]')).not.toBeNull()
  })

  it('rejects javascript: and data: URLs and renders the illustration', () => {
    for (const url of ['javascript:alert(1)', 'data:image/png;base64,AAAA']) {
      render({ item: { name: 'Bad', image: { url } }, category: 'events', destination: 'Rome' })
      expect(q('img')).toBeNull()
      expect(q('[data-testid="item-hero-illustration"]')).not.toBeNull()
    }
  })

  it('labels the illustration accessibly and visibly', () => {
    render({ item: { name: 'Kyoto Jazz Night' }, category: 'events', destination: 'Kyoto' })
    const ill = q('[data-testid="item-hero-illustration"]')
    expect(ill.getAttribute('role')).toBe('img')
    expect(ill.getAttribute('aria-label')).toBe('Illustration — no photo available')
    expect(q('[data-testid="item-hero-illustration-caption"]').textContent).toBe('Illustration')
    expect(ill.getAttribute('data-category')).toBe('event')
    expect(ill.textContent).toContain('KJ')
    expect(ill.querySelector('svg')).not.toBeNull()
  })

  it('draws the same illustration for the same inputs and a different one otherwise', () => {
    const seedFor = (props) => {
      render(props)
      return q('[data-testid="item-hero-illustration"]').getAttribute('data-seed')
    }
    const a = seedFor({ item: { name: 'Sagrada Familia' }, category: 'places', destination: 'Barcelona' })
    const b = seedFor({ item: { name: 'Sagrada Familia' }, category: 'places', destination: 'Barcelona' })
    const c = seedFor({ item: { name: 'Park Güell' }, category: 'places', destination: 'Barcelona' })
    expect(a).toBe(b)
    expect(c).not.toBe(a)
  })

  it('gives each illustration unique SVG ids', () => {
    act(() => root.render(<>
      <ItemHero item={{ name: 'A' }} category="hotels" destination="Oslo" />
      <ItemHero item={{ name: 'A' }} category="hotels" destination="Oslo" />
    </>))
    const ids = [...container.querySelectorAll('linearGradient')].map((n) => n.id)
    expect(ids).toHaveLength(2)
    expect(ids[0]).not.toBe(ids[1])
  })

  it('handles a missing item', () => {
    render({ item: null, category: 'activities' })
    expect(q('[data-testid="item-hero-illustration"]')).not.toBeNull()
  })
})
