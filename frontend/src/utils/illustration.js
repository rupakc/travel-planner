// Pure helpers behind ItemHero (components/items/ItemHero.jsx).
//
// heroImageOf(item)       -> the item's REAL image ({url, alt, attribution,
//                            license, pageUrl, source}) when its URL is a safe
//                            http(s) URL, else null.
// buildIllustration(opts) -> a deterministic, abstract illustration spec
//                            (gradient, soft shapes, pattern, initials,
//                            category) used when an item has no photo.
//
// The illustration is deliberately abstract (gradient + circles + a pattern +
// initials + a category icon): it must never look like a photo of the real
// place. Same inputs always give the same spec (no Math.random, no Date), so
// a card never "flickers" between renders, SSR/tests are stable and two cards
// for the same item match. No network, no DOM.

/** Categories ItemHero knows; anything else renders the generic icon. */
export const HERO_CATEGORIES = ['hotel', 'activity', 'place', 'event', 'generic']

const CATEGORY_ALIASES = {
  hotel: 'hotel', hotels: 'hotel', stay: 'hotel', stays: 'hotel', lodging: 'hotel',
  activity: 'activity', activities: 'activity', tour: 'activity', tours: 'activity',
  walking_tours: 'activity', walkingtour: 'activity',
  place: 'place', places: 'place', places_to_see: 'place', placestosee: 'place', sight: 'place', sights: 'place',
  event: 'event', events: 'event', whats_on: 'event', whatson: 'event',
}

/** Maps section keys and singular/plural names to one of HERO_CATEGORIES. */
export function normalizeCategory(category) {
  const key = String(category ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_')
  return CATEGORY_ALIASES[key] || CATEGORY_ALIASES[key.replace(/_/g, '')] || 'generic'
}

/** The URL when it is an absolute http(s) URL (javascript:, data:, blob:, relative … -> null). */
export function safeImageUrl(value) {
  if (typeof value !== 'string') return null
  const raw = value.trim()
  if (!raw) return null
  try {
    const url = new URL(raw)
    if (url.protocol !== 'https:' && url.protocol !== 'http:') return null
    if (!url.hostname) return null
    return url.href
  } catch {
    return null
  }
}

const cleanText = (v) => (typeof v === 'string' && v.trim() ? v.trim() : null)

/**
 * The item's real image, normalised, or null. Reads the C5 `image` object and,
 * for older payloads, a plain `image_url` string (walking tours, must-include).
 */
export function heroImageOf(item) {
  if (!item || typeof item !== 'object') return null
  const img = item.image
  if (img && typeof img === 'object') {
    const url = safeImageUrl(img.url)
    if (url) {
      return {
        url,
        alt: cleanText(img.alt),
        attribution: cleanText(img.attribution),
        license: cleanText(img.license),
        pageUrl: safeImageUrl(img.page_url),
        source: cleanText(img.source),
      }
    }
  }
  const legacy = safeImageUrl(typeof img === 'string' ? img : item.image_url)
  return legacy
    ? { url: legacy, alt: null, attribution: null, license: null, pageUrl: null, source: 'provider' }
    : null
}

/** 32-bit FNV-1a hash of a string (stable across engines). */
export function hashString(str) {
  let h = 0x811c9dc5
  const s = String(str ?? '')
  for (let i = 0; i < s.length; i += 1) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return h >>> 0
}

// mulberry32: a tiny seeded PRNG, so the shapes are reproducible per seed.
function prng(seed) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const norm = (s) => String(s ?? '').normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')

// Words skipped for initials when the name has other words ("The Louvre" -> "L",
// "Museo del Prado" -> "MP"). Lower-case, compared after normalisation.
const STOPWORDS = new Set([
  'the', 'a', 'an', 'of', 'and', 'at', 'in', 'on', 'for', 'to',
  'la', 'le', 'les', 'l', 'd', 'el', 'los', 'las', 'de', 'del', 'des', 'du', 'da', 'do', 'di', 'della',
  'der', 'die', 'das', 'den', 'und', 'et', 'y', 'e', 'à', 'au', 'aux', 'al', 'il', 'lo',
])

/** Up to two initials from a name, Unicode-aware ("Musée d'Orsay" -> "MO"). */
export function initialsOf(name) {
  const words = String(name ?? '').normalize('NFKC').match(/[\p{L}\p{N}]+/gu) || []
  const kept = words.filter((w) => !STOPWORDS.has(w.toLowerCase()))
  const pick = (kept.length ? kept : words).slice(0, 2)
  return pick.map((w) => Array.from(w)[0].toLocaleUpperCase()).join('')
}

const PATTERNS = ['dots', 'grid', 'diagonal', 'waves']

const round = (n, d = 1) => Math.round(n * 10 ** d) / 10 ** d

/**
 * Deterministic illustration spec.
 * The destination sets the palette family (cards of one trip feel related);
 * the item name nudges the hue and lays out the shapes and pattern, so items
 * in one destination still differ. Colours are dark enough for white text.
 *
 * @param {{category?: string, destination?: string, name?: string}} opts
 * @returns {{seed: number, category: string, initials: string,
 *   from: string, to: string, glow: string, angle: number, pattern: string,
 *   shapes: Array<{cx: number, cy: number, r: number, opacity: number}>,
 *   wave: string, width: number, height: number}}
 */
export function buildIllustration({ category, destination, name } = {}) {
  const cat = normalizeCategory(category)
  const destHash = hashString(`dest:${norm(destination)}`)
  const nameHash = hashString(`item:${cat}:${norm(name)}`)
  const seed = (destHash ^ Math.imul(nameHash, 0x9e3779b1)) >>> 0
  const rand = prng(seed)

  // Base hue from the destination; the item shifts it by up to +-24 degrees.
  const baseHue = destHash % 360
  const hue = (baseHue + (nameHash % 49) - 24 + 360) % 360
  const hue2 = (hue + 28 + Math.floor(rand() * 30)) % 360
  const sat = 58 + Math.floor(rand() * 16) // 58-73 %
  const from = `hsl(${hue} ${sat}% 42%)`
  const to = `hsl(${hue2} ${Math.min(sat + 8, 80)}% 28%)`
  const glow = `hsl(${(hue + 180) % 360} 85% 70%)`

  const width = 320
  const height = 180
  const shapes = Array.from({ length: 3 }, (_, i) => ({
    cx: round(rand() * width),
    cy: round(rand() * height),
    r: round(36 + rand() * 64 + i * 6),
    opacity: round(0.08 + rand() * 0.14, 2),
  }))

  // One soft abstract wave along the bottom (not a skyline: nothing figurative).
  const y0 = round(height * (0.62 + rand() * 0.16))
  const c1 = round(height * (0.45 + rand() * 0.35))
  const c2 = round(height * (0.5 + rand() * 0.35))
  const wave = `M0 ${y0} C ${width * 0.3} ${c1}, ${width * 0.65} ${c2}, ${width} ${y0} L ${width} ${height} L 0 ${height} Z`

  return {
    seed,
    category: cat,
    initials: initialsOf(name) || initialsOf(destination),
    from,
    to,
    glow,
    angle: [120, 135, 150, 160][nameHash % 4],
    pattern: PATTERNS[(nameHash >>> 3) % PATTERNS.length],
    shapes,
    wave,
    width,
    height,
  }
}
