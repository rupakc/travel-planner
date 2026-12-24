import { describe, it, expect } from 'vitest'
import { isStockUrl } from './stockPhotos'
import { heroImageOf } from './illustration'

describe('isStockUrl', () => {
  it('knows the libraries on any of their hosts', () => {
    for (const u of ['https://c8.alamy.com/a.jpg', 'https://media.gettyimages.co.uk/a.jpg', 'https://t3.ftcdn.net/a.jpg',
      'https://stock.adobe.com/a', 'https://previews.123rf.com/a.jpg']) expect(isStockUrl(u), u).toBe(true)
  })
  it('leaves other sites and junk alone', () => {
    for (const u of ['https://www.stockholm.se/a.jpg', 'https://images.pexels.com/a.jpg', 'https://x.org/alamy.jpg', '', null]) {
      expect(isStockUrl(u), String(u)).toBe(false)
    }
  })
})

describe('heroImageOf without watermarks', () => {
  it('has no image when the picture or its page is a stock library', () => {
    expect(heroImageOf({ image: { url: 'https://c8.alamy.com/a.jpg' } })).toBeNull()
    expect(heroImageOf({ image: { url: 'https://x.org/a.jpg', page_url: 'https://www.alamy.com/a.html' } })).toBeNull()
    expect(heroImageOf({ image_url: 'https://c8.alamy.com/a.jpg' })).toBeNull()
  })
  it('drops only a stock spare address', () => {
    const img = heroImageOf({ image: { url: 'https://x.org/a.jpg', fallback_url: 'https://c8.alamy.com/a.jpg' } })
    expect(img.url).toBe('https://x.org/a.jpg')
    expect(img.fallbackUrl).toBeUndefined()
  })
})
