// Map tiles for every Leaflet map (Itinerary Studio, trip recap, link import).
//
// The backend names the tile provider in GET /api/config as an additive block:
//   map: { provider, tile_url, attribution, subdomains: [..] | null, max_zoom, labels: "en" }
// chosen for English labels and a Google-Maps-like look. An older backend has no
// `map` block (or /config 404s): we fall back to today's OpenStreetMap tiles.
//
// Everything from /config is treated as untrusted input:
//   - tile_url must be an absolute https:// Leaflet template with {z} {x} {y}
//     and only placeholders Leaflet can fill on its own ({s} {r} {-y}); any
//     other template (http, protocol-relative, data:, unknown {apikey}) is
//     rejected and the whole block falls back to OSM.
//   - attribution is HTML that Leaflet writes with innerHTML, so it is rebuilt
//     from text plus https <a> links only. A provider without an attribution is
//     rejected (its licence needs one), never shown unattributed.

export const OSM_TILES = Object.freeze({
  provider: 'osm',
  url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',
  subdomains: Object.freeze(['a', 'b', 'c']),
  maxZoom: 19,
  tileSize: 256,
  zoomOffset: 0,
  labels: null, // OSM labels are in each place's local language
  fromConfig: false,
})

const ALLOWED_PLACEHOLDERS = new Set(['s', 'z', 'x', 'y', '-y', 'r'])
const MAX_URL_LEN = 2048
const MAX_ATTRIBUTION_LEN = 2000

/** True for an absolute https Leaflet tile template we can safely hand to Leaflet. */
export function isSafeTileUrl(url) {
  if (typeof url !== 'string' || !url || url.length > MAX_URL_LEN) return false
  if (!/^https:\/\//i.test(url)) return false
  if (/[\s"'<>\\`]/.test(url)) return false
  const names = [...url.matchAll(/\{([^}]*)\}/g)].map((m) => m[1])
  if (!names.every((n) => ALLOWED_PLACEHOLDERS.has(n))) return false
  if (!['z', 'x', 'y'].every((n) => names.includes(n) || (n === 'y' && names.includes('-y')))) return false
  // Unbalanced braces are a broken template.
  if ((url.match(/[{}]/g) || []).length !== names.length * 2) return false
  try {
    const probe = new URL(url.replace(/\{-?[a-z]+\}/g, '0'))
    return probe.protocol === 'https:' && !!probe.hostname && !probe.username && !probe.password
  } catch {
    return false
  }
}

const ENTITY = /^&(?:[a-zA-Z][a-zA-Z0-9]{1,31}|#\d{1,7}|#x[0-9a-fA-F]{1,6});/

function escapeText(s) {
  let out = ''
  for (let i = 0; i < s.length; i++) {
    const c = s[i]
    if (c === '&') {
      const m = s.slice(i).match(ENTITY)
      if (m) { out += m[0]; i += m[0].length - 1 } else out += '&amp;'
    } else if (c === '<') out += '&lt;'
    else if (c === '>') out += '&gt;'
    else out += c
  }
  return out
}

const escapeAttr = (s) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

function hrefOf(tag) {
  const m = tag.match(/\shref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i)
  const raw = (m && (m[1] ?? m[2] ?? m[3]) || '').replace(/&amp;/g, '&').trim()
  if (!/^https:\/\//i.test(raw)) return null
  try {
    const u = new URL(raw)
    return u.protocol === 'https:' ? u.href : null
  } catch {
    return null
  }
}

/**
 * Rebuilds provider attribution HTML as text plus https links only (target
 * _blank, rel noopener). Every other tag and attribute is dropped. `tid`
 * marks each link for telemetry (data-tid, never the link text).
 */
export function sanitizeAttribution(html, tid) {
  if (typeof html !== 'string') return ''
  const src = html.slice(0, MAX_ATTRIBUTION_LEN)
  const tidAttr = tid && /^[a-z0-9._-]+$/i.test(tid) ? ` data-tid="${tid}"` : ''
  let out = ''
  let open = false
  const re = /<\/?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>|<!--[\s\S]*?-->/g
  let last = 0
  let m
  while ((m = re.exec(src)) !== null) {
    out += escapeText(src.slice(last, m.index))
    last = re.lastIndex
    const tag = m[0]
    const name = (m[1] || '').toLowerCase()
    if (name !== 'a') continue // drop every other tag (and comments), keep its text
    if (tag.startsWith('</')) {
      if (open) { out += '</a>'; open = false }
      continue
    }
    if (open) { out += '</a>'; open = false }
    const href = hrefOf(tag)
    if (href) {
      out += `<a href="${escapeAttr(href)}" target="_blank" rel="noopener noreferrer"${tidAttr}>`
      open = true
    }
  }
  // A trailing "<" without ">" is text, not a tag.
  out += escapeText(src.slice(last))
  if (open) out += '</a>'
  return out.trim()
}

function subdomainsOf(value, url) {
  if (!url.includes('{s}')) return []
  const list = Array.isArray(value) ? value : typeof value === 'string' ? value.split('') : null
  const clean = (list || []).filter((s) => typeof s === 'string' && /^[a-z0-9-]{1,16}$/i.test(s)).slice(0, 16)
  return clean.length ? clean : ['a', 'b', 'c'] // Leaflet's own default
}

function maxZoomOf(value) {
  const n = Number(value)
  return Number.isInteger(n) && n >= 1 && n <= 22 ? n : 19
}

// Tile size (256 default; a provider such as Esri serves 512 px) and the
// matching Leaflet zoomOffset (0 for 256, -1 for 512). Unknown values fall
// back to the ordinary 256/0, so an odd config can never break the grid.
function tileSizeOf(value) {
  return Number(value) === 512 ? 512 : 256
}
function zoomOffsetOf(value, size) {
  const n = Number(value)
  if (n === 0 || n === -1 || n === -2) return n
  return size === 512 ? -1 : 0 // sensible default from the tile size
}

/**
 * The tile set to draw, from a /api/config answer: its validated `map` block,
 * else OpenStreetMap. Pure; never throws.
 */
export function resolveMapTiles(config) {
  const block = config && typeof config === 'object' ? config.map : null
  if (!block || typeof block !== 'object' || Array.isArray(block)) return OSM_TILES
  const url = typeof block.tile_url === 'string' ? block.tile_url.trim() : ''
  if (!isSafeTileUrl(url)) return OSM_TILES
  const attribution = sanitizeAttribution(block.attribution)
  if (!attribution.replace(/<[^>]*>/g, '').trim()) return OSM_TILES // licence: never unattributed
  const tileSize = tileSizeOf(block.tile_size)
  return Object.freeze({
    provider: typeof block.provider === 'string' && /^[a-z0-9_.-]{1,40}$/i.test(block.provider) ? block.provider : 'custom',
    url,
    attribution,
    subdomains: Object.freeze(subdomainsOf(block.subdomains, url)),
    maxZoom: maxZoomOf(block.max_zoom),
    tileSize,
    zoomOffset: zoomOffsetOf(block.zoom_offset, tileSize),
    labels: typeof block.labels === 'string' ? block.labels : null,
    fromConfig: true,
  })
}

/** True when the tiles promise English place labels. */
export const englishLabels = (tiles) => tiles?.labels === 'en'

/**
 * React key for <TileLayer>: it changes with the provider, so a different
 * provider swaps the whole layer (url, attribution, zoom) cleanly.
 */
export const tileLayerKey = (tiles) => `${(tiles || OSM_TILES).provider}|${(tiles || OSM_TILES).url}`

/** Props for react-leaflet's <TileLayer> (pass `key={tileLayerKey(tiles)}` alongside). */
export function tileLayerProps(tiles, tid) {
  const t = tiles || OSM_TILES
  const props = {
    url: t.url,
    attribution: sanitizeAttribution(t.attribution, tid),
    maxZoom: t.maxZoom,
    maxNativeZoom: t.maxZoom,
    // A 512 px provider (e.g. Esri) needs tileSize 512 + zoomOffset -1 so labels
    // render at full size; OSM keeps the Leaflet defaults (256 / 0).
    tileSize: t.tileSize || 256,
    zoomOffset: t.zoomOffset || 0,
  }
  if (t.subdomains?.length) props.subdomains = [...t.subdomains]
  return props
}
