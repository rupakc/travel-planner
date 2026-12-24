import { isStockUrl } from './stockPhotos'

// Pure helpers behind ItemHero (components/items/ItemHero.jsx).
//
// safeImageUrl(value) -> the URL when it is an absolute http(s) URL, else null.
// heroImageOf(item)   -> the item's REAL image ({url, alt, attribution,
//                        license, pageUrl, source}) when its URL is a safe
//                        http(s) URL, else null. `fallbackUrl` (the same photo
//                        elsewhere) and `depicts` (what a photo that is not of
//                        the item itself shows) only when the backend sent them.
//                        A stock library's (watermarked) picture is no image.
//
// ItemHero shows ONLY a real photo (with its credit) or nothing: there is no
// generated illustration / initials fallback. Real images come from the
// backend (services/item_images.py) — never fabricated, never a placeholder.
// No network, no DOM.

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

const usable = (value) => {
  const url = safeImageUrl(value)
  return url && !isStockUrl(url) ? url : null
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
    const url = usable(img.url)
    if (url && !isStockUrl(img.page_url)) {
      const fallbackUrl = usable(img.fallback_url)
      const depicts = cleanText(img.depicts)
      return {
        url,
        alt: cleanText(img.alt),
        attribution: cleanText(img.attribution),
        license: cleanText(img.license),
        pageUrl: safeImageUrl(img.page_url),
        source: cleanText(img.source),
        ...(fallbackUrl && fallbackUrl !== url ? { fallbackUrl } : {}),
        ...(depicts ? { depicts } : {}),
      }
    }
  }
  const legacy = usable(typeof img === 'string' ? img : item.image_url)
  return legacy
    ? { url: legacy, alt: null, attribution: null, license: null, pageUrl: null, source: 'provider' }
    : null
}
