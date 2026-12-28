import { describe, it, expect } from 'vitest'
import { nearbyDistance, priceSymbol, nearbyAccent } from './liveResults'
import { nearbyModalContent } from './nearbyDetail'

// A tiny stand-in for i18next's t: echoes the key, appending any interpolation
// opts so tests can assert which values were passed through.
const t = (key, opts = {}) => {
  const entries = Object.entries(opts).map(([k, v]) => `${k}=${v}`)
  return entries.length ? `${key}(${entries.join(',')})` : key
}
const fmt = (n, o = {}) => (o.maximumFractionDigits === 1 ? Number(n).toFixed(1) : String(n))

describe('nearbyDistance', () => {
  it('reads in metres under ~950 m, rounded to 10 m', () => {
    expect(nearbyDistance(0)).toEqual({ unit: 'm', value: 0 })
    expect(nearbyDistance(347)).toEqual({ unit: 'm', value: 350 })
    expect(nearbyDistance(949)).toEqual({ unit: 'm', value: 950 })
  })
  it('reads in km above that, one decimal', () => {
    expect(nearbyDistance(950)).toEqual({ unit: 'km', value: 1 })
    expect(nearbyDistance(2340)).toEqual({ unit: 'km', value: 2.3 })
  })
  it('is null for missing or bad values (never invented)', () => {
    expect(nearbyDistance(null)).toBeNull()
    expect(nearbyDistance(undefined)).toBeNull()
    expect(nearbyDistance(-5)).toBeNull()
    expect(nearbyDistance('100')).toBeNull()
    expect(nearbyDistance(NaN)).toBeNull()
  })
})

describe('priceSymbol', () => {
  it('maps 1–4 to $ symbols', () => {
    expect(priceSymbol(1)).toBe('$')
    expect(priceSymbol(4)).toBe('$$$$')
  })
  it('is null outside 1–4 (0 = Free is the caller\'s job)', () => {
    expect(priceSymbol(0)).toBeNull()
    expect(priceSymbol(5)).toBeNull()
    expect(priceSymbol(2.5)).toBeNull()
    expect(priceSymbol(undefined)).toBeNull()
  })
})

describe('nearbyAccent', () => {
  it('gems always stand out in fuchsia', () => {
    expect(nearbyAccent('see', 'gem')).toBe('fuchsia')
    expect(nearbyAccent('eat', 'gem')).toBe('fuchsia')
  })
  it('otherwise follows the section', () => {
    expect(nearbyAccent('see', 'popular')).toBe('teal')
    expect(nearbyAccent('eat', 'personalized')).toBe('amber')
    expect(nearbyAccent('shop')).toBe('purple')
    expect(nearbyAccent('stay')).toBe('sky')
    expect(nearbyAccent('unknown')).toBe('teal')
  })
})

describe('nearbyModalContent', () => {
  it('returns null without an item', () => {
    expect(nearbyModalContent(null, 'see', t, fmt)).toBeNull()
  })

  it('builds facts, about, hours, reviews and website — only from real fields', () => {
    const item = {
      name: 'Belém Tower', primary_type: 'Historical landmark',
      rating: 4.7, review_count: 12000, price_level: 0, distance_m: 350, open_now: true,
      address: 'Av. Brasília', summary: 'A 16th-century fort.',
      description: 'A fortified tower on the Tagus, built 1514–1519.',
      hours: ['Mon–Sun 10:00–17:30'],
      review_quotes: [
        { text: 'Stunning at sunset.', author: 'Ana', when: 'a month ago' },
        { text: 'Worth the queue.' },
      ],
      website: 'https://torrebelem.pt', maps_uri: 'https://maps.google.com/?cid=1',
    }
    const c = nearbyModalContent(item, 'see', t, fmt)
    expect(c.title).toBe('Belém Tower')
    expect(c.subtitle).toBe('Historical landmark')
    expect(c.accent).toBe('teal')
    expect(c.bookingUrl).toBe('https://maps.google.com/?cid=1')

    const facts = c.rows.find(r => r.type === 'facts').items
    const labels = facts.map(f => f.label)
    expect(labels).toContain('nearby.detail.rating')
    expect(facts.find(f => f.label === 'nearby.detail.rating').value).toContain('reviews=12000')
    expect(facts.find(f => f.label === 'nearby.detail.price').value).toBe('nearby.pill.free')
    expect(facts.find(f => f.label === 'nearby.detail.distance').value).toContain('nearby.pill.distM')
    expect(facts.find(f => f.label === 'nearby.detail.status').value).toBe('nearby.pill.openNow')
    expect(facts.find(f => f.label === 'nearby.detail.address').value).toBe('Av. Brasília')

    // Fuller description as About, the one-liner as a "why go" note below it.
    const about = c.rows.find(r => r.title === 'nearby.detail.about')
    expect(about.text).toMatch(/fortified tower/)
    expect(c.rows.find(r => r.title === 'nearby.detail.why').text).toBe('A 16th-century fort.')

    expect(c.rows.find(r => r.title === 'nearby.detail.hours').items).toEqual(['Mon–Sun 10:00–17:30'])

    // Review quotes (max 3) with attribution note on the first.
    const reviewsIdx = c.rows.findIndex(r => r.title === 'nearby.detail.reviews')
    expect(c.rows[reviewsIdx].text).toBe('Stunning at sunset.')
    expect(c.rows[reviewsIdx + 1]).toEqual({ type: 'note', text: '— Ana · a month ago' })
    expect(c.rows.some(r => r.text === 'Worth the queue.')).toBe(true)

    const links = c.rows.find(r => r.type === 'links')
    expect(links.items[0].url).toMatch(/^https:\/\/torrebelem\.pt\/?$/)
  })

  it('omits everything absent and keeps a bare item clean', () => {
    const c = nearbyModalContent({ name: 'Mystery spot', summary: 'A quiet corner.' }, 'eat', t, fmt)
    expect(c.rows.some(r => r.type === 'facts')).toBe(false)
    expect(c.rows.find(r => r.title === 'nearby.detail.about').text).toBe('A quiet corner.')
    // summary alone (no description) → no duplicate "why go"
    expect(c.rows.some(r => r.title === 'nearby.detail.why')).toBe(false)
    expect(c.bookingUrl).toBeUndefined()
  })

  it('never emits an unsafe website or maps link', () => {
    const c = nearbyModalContent(
      { name: 'X', website: 'javascript:alert(1)', maps_uri: 'javascript:void(0)' }, 'see', t, fmt)
    expect(c.rows.some(r => r.type === 'links')).toBe(false)
    expect(c.bookingUrl).toBeUndefined()
  })
})
