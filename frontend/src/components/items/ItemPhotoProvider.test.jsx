// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import '../../i18n'
import { fetchItemImages } from '../../services/api'
import ItemHero from './ItemHero'
import ItemPhotoProvider, { createPhotoRequests } from './ItemPhotoProvider'

vi.mock('../../services/api', () => ({ fetchItemImages: vi.fn() }))
globalThis.IS_REACT_ACT_ENVIRONMENT = true

const photo = (name, extra = {}) => ({ url: `https://x.org/${name}.jpg`, source: 'search', attribution: 'x.org', ...extra })

describe('ItemHero inside an ItemPhotoProvider', () => {
  let container, root
  const q = (sel) => container.querySelector(sel)
  const src = () => q('img')?.getAttribute('src')
  const show = (items, props = {}) => act(() => root.render(
    <ItemPhotoProvider token="t" ready {...props}>
      {items.map(item => <ItemHero key={item.name} item={item} category="hotel" destination="Lisbon" />)}
    </ItemPhotoProvider>,
  ))
  const settle = () => act(() => vi.advanceTimersByTimeAsync(200))
  const fail = () => act(async () => { q('img').dispatchEvent(new Event('error')) })

  beforeEach(() => {
    vi.useFakeTimers()
    fetchItemImages.mockReset()
    container = document.body.appendChild(document.createElement('div'))
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
    vi.useRealTimers()
  })

  it('asks once for all cards without a photo and shows the answers', async () => {
    fetchItemImages.mockResolvedValue([photo('one'), photo('two')])
    show([{ name: 'One', city: 'Lisbon', price: 5 }, { name: 'Two' }, { name: 'Has', image: photo('has') }])
    expect(container.querySelectorAll('[data-testid="item-hero-skeleton"]')).toHaveLength(3)
    await settle()
    expect(fetchItemImages.mock.calls).toEqual([[{
      section: 'hotels', destination: 'Lisbon', failedUrls: [],
      items: [{ name: 'One', city: 'Lisbon' }, { name: 'Two' }],
    }, 't']])
    expect([...container.querySelectorAll('img')].map(i => i.getAttribute('src'))).toEqual([
      'https://x.org/one.jpg', 'https://x.org/two.jpg', 'https://x.org/has.jpg',
    ])
  })

  it('is calm and never asks when the feature is off', async () => {
    // features.item_images is false -> enabled={false}: cards with no photo
    // render nothing (no shimmer), and the backend is never asked. A card that
    // already carries its own photo still shows it.
    fetchItemImages.mockResolvedValue([photo('nope')])
    show([{ name: 'One' }, { name: 'Has', image: photo('has') }], { enabled: false })
    await settle()
    expect(fetchItemImages).not.toHaveBeenCalled()
    // The photo-less card renders nothing at all (no element, no shimmer); only
    // the card with its own photo stays.
    expect(container.querySelectorAll('[data-testid="item-hero"]')).toHaveLength(1)
    expect([...container.querySelectorAll('img')].map(i => i.getAttribute('src'))).toEqual([
      'https://x.org/has.jpg',
    ])
  })

  it('waits until the search has finished', async () => {
    fetchItemImages.mockResolvedValue([photo('one')])
    show([{ name: 'One' }], { ready: false })
    await settle()
    expect(fetchItemImages).not.toHaveBeenCalled()
    expect(q('[data-testid="item-hero-skeleton"]')).not.toBeNull()
    show([{ name: 'One' }])
    await settle()
    expect(src()).toBe('https://x.org/one.jpg')
  })

  it('tries the spare address, then asks for another photo', async () => {
    fetchItemImages.mockResolvedValue([photo('new')])
    show([{ name: 'One', image: photo('old', { fallback_url: 'https://y.org/old.jpg' }) }])
    await fail()
    expect(src()).toBe('https://y.org/old.jpg')
    await fail()
    await settle()
    expect(fetchItemImages.mock.calls[0][0].failedUrls).toEqual(['https://x.org/old.jpg', 'https://y.org/old.jpg'])
    expect(src()).toBe('https://x.org/new.jpg')
  })

  it('stops after two answers that do not load', async () => {
    fetchItemImages.mockResolvedValueOnce([photo('a')]).mockResolvedValueOnce([photo('b')])
    show([{ name: 'One' }])
    await settle()
    await fail()
    await settle()
    expect(src()).toBe('https://x.org/b.jpg')
    await fail()
    await settle()
    expect(fetchItemImages).toHaveBeenCalledTimes(2)
    expect(q('[data-testid="item-hero"]')).toBeNull()
  })

  it('replaces a watermarked stock photo of an older plan without loading it', async () => {
    fetchItemImages.mockResolvedValue([photo('clean')])
    show([{ name: 'One', image: photo('x', { url: 'https://c8.alamy.com/comp/a.jpg' }) }])
    expect(q('img')).toBeNull()
    await settle()
    expect(src()).toBe('https://x.org/clean.jpg')
  })

  it('says so when a photo is not of the item itself', async () => {
    fetchItemImages.mockResolvedValue([photo('area', { alt: 'Lisbon', depicts: 'Lisbon', attribution: 'Lisbon · Ana / Wikimedia Commons' })])
    show([{ name: 'One' }])
    await settle()
    expect(q('[data-testid="item-hero-credit"]').textContent).toBe('Illustrative photo: Lisbon · Ana / Wikimedia Commons')
    expect(q('img').getAttribute('alt')).toBe('Lisbon')
  })

  it('renders nothing when the backend finds none', async () => {
    fetchItemImages.mockResolvedValue([null])
    show([{ name: 'One' }])
    await settle()
    expect(container.firstChild).toBeNull()
  })
})

describe('createPhotoRequests', () => {
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => { vi.useRealTimers() })
  const ask = (n, category = 'event') => ({ category, destination: 'Lisbon', item: { name: `E${n}` } })

  it('splits long lists, and keeps answers', async () => {
    const fetchImages = vi.fn(async ({ items }) => items.map(i => photo(i.name)))
    const request = createPhotoRequests(fetchImages)
    const all = Promise.all(Array.from({ length: 30 }, (_, i) => request(ask(i))))
    await vi.advanceTimersByTimeAsync(200)
    expect((await all).map(i => i.url)).toEqual(Array.from({ length: 30 }, (_, i) => `https://x.org/E${i}.jpg`))
    expect(fetchImages.mock.calls.map(([a]) => a.items.length)).toEqual([12, 12, 6])
    await request(ask(3))
    expect(fetchImages).toHaveBeenCalledTimes(3)
  })

  it('stops asking a backend that has no such route', async () => {
    const fetchImages = vi.fn().mockRejectedValue({ response: { status: 404 } })
    const request = createPhotoRequests(fetchImages)
    const first = request(ask(1))
    await vi.advanceTimersByTimeAsync(200)
    expect(await first).toBeNull()
    const second = request(ask(2, 'place'))
    await vi.advanceTimersByTimeAsync(200)
    expect(await second).toBeNull()
    expect(fetchImages).toHaveBeenCalledTimes(1)
  })
})
