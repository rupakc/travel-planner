import { describe, it, expect } from 'vitest'
import {
  buildIllustration, hashString, heroImageOf, initialsOf, normalizeCategory, safeImageUrl,
} from './illustration'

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

describe('normalizeCategory', () => {
  it('maps section keys and singular/plural names', () => {
    expect(normalizeCategory('hotels')).toBe('hotel')
    expect(normalizeCategory('Activity')).toBe('activity')
    expect(normalizeCategory('places_to_see')).toBe('place')
    expect(normalizeCategory('places-to-see')).toBe('place')
    expect(normalizeCategory('events')).toBe('event')
    expect(normalizeCategory('flights')).toBe('generic')
    expect(normalizeCategory(undefined)).toBe('generic')
  })
})

describe('initialsOf', () => {
  it('takes up to two initials, skipping articles', () => {
    expect(initialsOf('The Louvre')).toBe('L')
    expect(initialsOf('Museo del Prado')).toBe('MP')
    expect(initialsOf("Musée d'Orsay")).toBe('MO')
    expect(initialsOf('hotel granvia kyoto')).toBe('HG')
    expect(initialsOf('Jazz à la Villette')).toBe('JV')
    expect(initialsOf('東京タワー')).toBe('東')
    expect(initialsOf('')).toBe('')
    expect(initialsOf('The')).toBe('T')
  })
})

describe('buildIllustration', () => {
  const a = { category: 'hotels', destination: 'Paris', name: 'Hotel Lutetia' }
  it('is deterministic for the same inputs (case/space insensitive)', () => {
    expect(buildIllustration(a)).toEqual(buildIllustration({ ...a }))
    expect(buildIllustration(a)).toEqual(buildIllustration({ category: 'hotel', destination: ' paris ', name: 'hotel  lutetia' }))
  })
  it('differs for different items, destinations and categories', () => {
    const base = buildIllustration(a)
    expect(buildIllustration({ ...a, name: 'Le Bristol' }).seed).not.toBe(base.seed)
    expect(buildIllustration({ ...a, destination: 'Tokyo' }).seed).not.toBe(base.seed)
    expect(buildIllustration({ ...a, category: 'events' }).seed).not.toBe(base.seed)
    expect(buildIllustration({ ...a, destination: 'Tokyo' }).from).not.toBe(base.from)
  })
  it('returns a well-formed spec', () => {
    const s = buildIllustration(a)
    expect(s.category).toBe('hotel')
    expect(s.initials).toBe('HL')
    expect(s.from).toMatch(/^hsl\(\d+ \d+% \d+%\)$/)
    expect(s.shapes).toHaveLength(3)
    for (const c of s.shapes) {
      expect(c.r).toBeGreaterThan(0)
      expect(c.opacity).toBeGreaterThan(0)
      expect(c.opacity).toBeLessThan(0.3)
    }
    expect(['dots', 'grid', 'diagonal', 'waves']).toContain(s.pattern)
    expect(s.wave).toMatch(/^M0 /)
  })
  it('copes with no inputs and uses destination initials without a name', () => {
    expect(() => buildIllustration()).not.toThrow()
    expect(buildIllustration({ destination: 'New York' }).initials).toBe('NY')
  })
  it('hashString is stable', () => {
    expect(hashString('abc')).toBe(hashString('abc'))
    expect(hashString('abc')).not.toBe(hashString('abd'))
  })
})
