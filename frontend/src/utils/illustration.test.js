import { describe, it, expect } from 'vitest'
import { heroImageOf, safeImageUrl } from './illustration'

describe('safeImageUrl', () => {
  it('keeps absolute http(s) URLs', () => {
    expect(safeImageUrl('https://upload.wikimedia.org/a.jpg')).toBe('https://upload.wikimedia.org/a.jpg')
    expect(safeImageUrl(' http://example.com/x.png ')).toBe('http://example.com/x.png')
  })
  it('rejects unsafe or non-absolute values', () => {
    for (const v of ['javascript:alert(1)', 'data:image/png;base64,AAAA', 'blob:https://x/1', '/img/a.jpg',
      '//cdn.example.com/a.jpg', 'ftp://x/a.jpg', '', '   ', null, undefined, 42, {}]) {
      expect(safeImageUrl(v), String(v)).toBeNull()
    }
  })
})

describe('heroImageOf', () => {
  it('normalises the C5 image object', () => {
    expect(heroImageOf({ image: {
      url: 'https://upload.wikimedia.org/a.jpg', source: 'wikimedia', alt: ' Eiffel Tower ',
      attribution: 'Jane Doe', license: 'CC BY-SA 4.0', page_url: 'https://commons.wikimedia.org/wiki/File:A.jpg',
    } })).toEqual({
      url: 'https://upload.wikimedia.org/a.jpg', alt: 'Eiffel Tower', attribution: 'Jane Doe',
      license: 'CC BY-SA 4.0', pageUrl: 'https://commons.wikimedia.org/wiki/File:A.jpg', source: 'wikimedia',
    })
  })
  it('drops an unsafe page_url but keeps the image', () => {
    expect(heroImageOf({ image: { url: 'https://x.org/a.jpg', page_url: 'javascript:x' } }).pageUrl).toBeNull()
  })
  it('falls back to a legacy image_url', () => {
    expect(heroImageOf({ image_url: 'https://x.org/b.jpg' })).toMatchObject({ url: 'https://x.org/b.jpg', source: 'provider' })
  })
  it('returns null for no image or unsafe URLs', () => {
    expect(heroImageOf(null)).toBeNull()
    expect(heroImageOf({})).toBeNull()
    expect(heroImageOf({ image: { url: 'javascript:alert(1)' } })).toBeNull()
    expect(heroImageOf({ image: { url: 'data:image/png;base64,AA' }, image_url: 'data:x' })).toBeNull()
  })
})
