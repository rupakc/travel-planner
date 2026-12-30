// Plan a trip from a link, pasted text or screenshots — pure helpers for the
// Search page's "From a link" mode and the Results page's link banner.
import i18n from '../i18n'

const tt = (key, opts) => i18n.t(`search:${key}`, opts)

export const MAX_MUST_INCLUDE = 25
export const MAX_IMAGES = 4
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif'])

// label / text read at use time so they follow a language switch
export const IMPORT_EXAMPLES = ['lisbon', 'tokyo', 'rome'].map((id) => ({
  id,
  get label() { return tt(`import.example.${id}.label`) },
  get text() { return tt(`import.example.${id}.text`) },
}))

const URL_LIKE = /^(https?:\/\/)?([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?([/?#]\S*)?$/i

/** What the traveller typed: a link, some text, or nothing. */
export function detectImportInput(raw) {
  const text = (raw || '').trim()
  if (!text) return { kind: 'empty' }
  if (!/\s/.test(text) && URL_LIKE.test(text)) {
    return { kind: 'url', url: /^https?:\/\//i.test(text) ? text : `https://${text}` }
  }
  return { kind: 'text' }
}

// ── Video imports (pure helpers; Android ports the same logic) ───────────────

/** An http(s) URL object for `raw` (adding https:// if missing), or null. */
function httpUrl(raw) {
  const text = (raw || '').trim()
  if (!text) return null
  try {
    const u = new URL(/^https?:\/\//i.test(text) ? text : `https://${text}`)
    return u.protocol === 'http:' || u.protocol === 'https:' ? u : null
  } catch { return null }
}

/**
 * The video platform a URL points at, or null for anything else.
 * `{ platform: 'youtube'|'tiktok'|'instagram', kind: 'video'|'shorts'|'reel' }`.
 * `VIDEO_CAPTION_FALLBACK` lists the platforms we can only read by caption.
 */
export const VIDEO_CAPTION_FALLBACK = new Set(['tiktok', 'instagram'])

export function detectVideoPlatform(raw) {
  const u = httpUrl(raw)
  if (!u) return null
  const host = u.hostname.replace(/^www\./i, '').toLowerCase()
  const path = u.pathname || '/'
  if (host === 'youtu.be' || host === 'youtube.com' || host.endsWith('.youtube.com')) {
    return { platform: 'youtube', kind: /^\/shorts\//i.test(path) ? 'shorts' : 'video' }
  }
  if (host === 'tiktok.com' || host.endsWith('.tiktok.com')) {
    return { platform: 'tiktok', kind: 'video' }
  }
  if (host === 'instagram.com' || host.endsWith('.instagram.com')) {
    return { platform: 'instagram', kind: /^\/reels?\//i.test(path) ? 'reel' : 'video' }
  }
  return null
}

/** Whole seconds → "m:ss" (or "h:mm:ss"); clamps negatives to 0. */
export function formatTimestamp(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0))
  const pad = (n) => String(n).padStart(2, '0')
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return h > 0 ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`
}

/**
 * A link that opens the video at `seconds`, or null when there is no reliable
 * deep seek. Only a standard YouTube watch/`youtu.be` link with a positive
 * offset gets `?t=<s>s`; Shorts `?t=` is unreliable, and every other platform
 * (TikTok/Instagram) has no seek — all return null so the UI never shows a
 * misleading "Watch at m:ss" for a link that won't actually seek. Null too when
 * `url` isn't an http(s) link.
 */
export function videoTimestampLink(url, seconds) {
  const u = httpUrl(url)
  if (!u) return null
  const s = Math.max(0, Math.floor(Number(seconds) || 0))
  const plat = detectVideoPlatform(url)
  if (plat?.platform === 'youtube' && plat.kind === 'video' && s > 0) {
    u.searchParams.set('t', `${s}s`)
    return u.toString()
  }
  return null
}

// Default auto-untick threshold; the live value comes from /config so backend,
// web and Android agree. Absent flag (old backend) ⇒ null ⇒ no auto-untick.
export const DEFAULT_LOW_CONFIDENCE = 0.35

/** The `import_low_confidence_threshold` from /config, or null when absent. */
export function lowConfidenceThreshold(config) {
  const v = config?.features?.import_low_confidence_threshold
  return typeof v === 'number' && v > 0 && v <= 1 ? v : null
}

const FRIENDLY = {
  network: () => tt('import.err.network'),
  rate_limited: () => tt('import.err.rateLimited'),
  unknown: () => tt('import.err.unknown'),
}
// What the error card offers: switch to pasted text / screenshots, or retry.
// Video codes (video_unsupported/live/private) map to the honest caption/
// screenshot fallback; ai_limit/ai_billing carry the server's message as-is.
const ACTIONS = {
  blocked_source: ['text', 'images'],
  paywall: ['text', 'images'],
  blocked_by_site: ['text', 'images'],
  empty_page: ['text', 'images'],
  unsupported_content: ['images'],
  unsupported_encoding: ['text', 'images'],
  not_found: ['text'],
  no_places: ['text'],
  timeout: ['retry', 'text'],
  unreachable: ['retry', 'text'],
  http_error: ['retry', 'text'],
  extract_failed: ['retry'],
  video_unsupported: ['text', 'images'],
  video_live: ['text', 'images'],
  video_private: ['text', 'images'],
  ai_limit: [],
  ai_billing: [],
  interrupted: ['retry', 'text'],
  rate_limited: ['retry'],
  network: ['retry'],
  unknown: ['retry'],
}

// Honest fallback copy for a streamed `{type:"error"}` frame when the backend
// sent no message. Error codes are IDENTICAL to the non-stream `_fail(...)`
// codes so both paths reuse the same cards (spec §1/§S6).
const STREAM_FRIENDLY = {
  video_unsupported: () => tt('import.err.videoUnsupported'),
  video_live: () => tt('import.err.videoLive'),
  video_private: () => tt('import.err.videoPrivate'),
  ai_limit: () => tt('import.err.aiLimit'),
  ai_billing: () => tt('import.err.aiLimit'),
  interrupted: () => tt('import.err.interrupted'),
  rate_limited: () => tt('import.err.rateLimited'),
  network: () => tt('import.err.network'),
}

/**
 * {code, message, actions} for a streamed import error (`error_code` + the
 * server's `error` text), mapped to the same cards as the non-stream path.
 * Pure — mirror-able to Android.
 */
export function importStreamErrorView(code, message) {
  const key = code || 'unknown'
  const msg = message || STREAM_FRIENDLY[key]?.() || FRIENDLY.unknown()
  return { code: key, message: msg, actions: ACTIONS[key] || ACTIONS.unknown }
}

/** {code, message, actions} for a failed import call, or null when cancelled. */
export function importErrorView(err) {
  if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || err?.name === 'AbortError') return null
  const res = err?.response
  if (!res) return { code: 'network', message: FRIENDLY.network(), actions: ACTIONS.network }
  const detail = res.data?.detail
  if (detail && typeof detail === 'object' && detail.code) {
    return { code: detail.code, message: detail.message || FRIENDLY.unknown(), actions: ACTIONS[detail.code] || [] }
  }
  if (res.status === 429) {
    // The server's wait-time message when it sent one, else friendly copy; a
    // retry is always offered (spec §3 honesty — never a dead "Something went
    // wrong" for a plain rate limit).
    return {
      code: 'rate_limited',
      message: typeof detail === 'string' && detail.trim() ? detail : FRIENDLY.rate_limited(),
      actions: ACTIONS.rate_limited,
    }
  }
  if (res.status === 413) {
    return {
      code: 'too_large',
      message: typeof detail === 'string' ? detail : tt('import.err.tooLarge'),
      actions: ['images'],
    }
  }
  return { code: 'unknown', message: FRIENDLY.unknown(), actions: ACTIONS.unknown }
}

/** Why a dropped file can't be used, or null when it's fine. */
// Files this big are refused before they are even decoded in the browser
export const MAX_SOURCE_IMAGE_BYTES = 40 * 1024 * 1024
// The upload limit applies to the base64 text (as on the server)
export const MAX_UPLOAD_BASE64 = 5 * 1024 * 1024

/**
 * Why a dropped file can't be used, or null when it's fine. With
 * `{ beforeShrink: true }` the 5 MB limit is not applied yet: the panel
 * shrinks the screenshot first and checks the upload size after.
 */
export function checkImageFile(file, { beforeShrink = false } = {}) {
  const type = (file?.type || '').toLowerCase()
  const name = (file?.name || '').toLowerCase()
  if (type === 'image/heic' || type === 'image/heif' || /\.hei[cf]$/.test(name)) {
    return tt('import.file.heic')
  }
  if (!IMAGE_TYPES.has(type)) return tt('import.file.notImage', { name: file?.name || tt('import.file.thatFile') })
  if (beforeShrink) {
    if (file.size > MAX_SOURCE_IMAGE_BYTES) return tt('import.file.tooBigSource', { name: file.name || tt('import.file.thatImage') })
    return null
  }
  if (file.size > MAX_IMAGE_BYTES) return tt('import.file.over5', { name: file.name || tt('import.file.thatImage') })
  return null
}

const addDaysIso = (iso, days) => {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10)
}

/** A month out by default, lasting `nights`. */
export function defaultImportDates(today, nights) {
  const departure = addDaysIso(today, 30)
  return { departure_date: departure, return_date: addDaysIso(departure, Math.max(1, nights || 1)) }
}

/**
 * Editable review state for a preview.
 *
 * Hotels a post mentions are worth seeing, not scheduling: they start unticked.
 * With a numeric `lowConfidence` threshold (from /config) a place the model was
 * unsure about (`confidence < threshold`) also starts unticked — not dropped,
 * so the traveller can tap it back in. Each place carries a `lowConfidence`
 * flag for the gentle "unsure about N" hint. When the threshold is null (an
 * older backend sends no flag) nothing is auto-unticked: today's behaviour.
 */
export function previewToDraft(preview, { lowConfidence = null } = {}) {
  let ticked = 0
  return {
    places: (preview.places || []).map((p) => {
      const unsure = lowConfidence != null && typeof p.confidence === 'number' && p.confidence < lowConfidence
      const selected = p.kind !== 'stay' && !unsure && ticked < MAX_MUST_INCLUDE
      if (selected) ticked += 1
      return { ...p, selected, lowConfidence: unsure }
    }),
    unresolved: (preview.unresolved || []).map((p) => ({ ...p, destination: null, selected: true })),
    stops: (preview.destinations || []).map((d) => ({ ...d, included: true })),
  }
}

/**
 * The Search form and on-the-way stops for planning the reviewed import
 * (fed to SearchPage's normal startSearch). Places of excluded stops are
 * dropped; at most MAX_MUST_INCLUDE places go in, in order.
 */
export function buildImportSearch({ form, preview, draft }) {
  const stops = draft.stops.filter((s) => s.included)
  const byName = new Map(stops.map((s) => [s.name, s]))
  const chosen = [...draft.places, ...draft.unresolved]
    .filter((p) => p.selected && p.destination && byName.has(p.destination))
    .slice(0, MAX_MUST_INCLUDE)
  const must_include = chosen.map((p) => {
    const stop = byName.get(p.destination)
    const exact = !p.approximate && p.lat != null && p.lng != null
    return {
      name: p.name.trim(),
      kind: p.kind || 'sight',
      city: stop.city,
      town: p.city && p.city !== stop.city ? p.city : null,
      lat: exact ? p.lat : null,
      lng: exact ? p.lng : null,
      note: p.note || null,
      quote: p.quote || null,
      verified: !!p.verified,
    }
  })
  const nights = stops.reduce((n, s) => n + Math.max(1, s.nights || 1), 0)
  const last = stops.at(-1)
  const interests = [...new Set([...(form.interests || []), ...(preview.interests || [])])]
  const source = preview.source || {}
  return {
    form: {
      ...form,
      destination: last?.name || '',
      return_date: addDaysIso(form.departure_date, Math.max(1, nights)),
      interests,
      must_include,
      import_source: { url: source.kind === 'url' ? source.url || null : null, title: preview.title || source.title || null },
    },
    stops: stops.slice(0, -1).map((s) => ({ city: s.name, nights: s.nights })),
  }
}

/**
 * The Results banner's numbers, or null for a trip without a link. Counted
 * from the itinerary as rendered (after the traveller's moves and removals),
 * never from the server's own report. `state`: pending | ready | failed.
 */
export function linkCoverageSummary(searchData, itinerary, { failed = false } = {}) {
  const wanted = searchData?.must_include || []
  if (!wanted.length) return null
  const title = searchData.import_source?.title || null
  const base = { total: wanted.length, inItinerary: 0, missing: [], title }
  if (failed || itinerary?.error) return { ...base, state: 'failed' }
  if (!itinerary?.days?.length) return { ...base, state: 'pending' }
  const linked = new Set()
  for (const day of itinerary.days) {
    for (const slot of day.slots || []) {
      if (!slot?.from_link) continue
      for (const name of slot.link_places?.length ? slot.link_places : [slot.link_place]) if (name) linked.add(name)
    }
    for (const x of day.link_extras || []) linked.add(x.name)
  }
  const missing = wanted.map((p) => p.name).filter((n) => !linked.has(n))
  return { ...base, inItinerary: wanted.length - missing.length, missing, state: 'ready' }
}

/** The Search page link that opens the import flow prefilled with `url`. */
export function chatImportLink(url) {
  return `/?import=${encodeURIComponent(url)}`
}

/** The http(s) link in a `?import=` query string, or null. */
export function importLinkFromQuery(search) {
  const value = new URLSearchParams(search || '').get('import')
  if (!value) return null
  try {
    const url = new URL(value.trim())
    return url.protocol === 'https:' || url.protocol === 'http:' ? value.trim() : null
  } catch {
    return null
  }
}

// Claude scales anything bigger down anyway; sending less is faster and
// keeps uploads far below proxy and API limits
export const MAX_IMAGE_EDGE = 1568

/** {width, height} scaled so the long edge is at most `max`. */
export function fitWithin(width, height, max = MAX_IMAGE_EDGE) {
  const scale = Math.min(1, max / Math.max(width, height))
  return { width: Math.round(width * scale), height: Math.round(height * scale) }
}

const blobToBase64 = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => {
    const result = String(reader.result || '')
    resolve(result.slice(result.indexOf(',') + 1))
  }
  reader.onerror = () => reject(reader.error || new Error('read failed'))
  reader.readAsDataURL(blob)
})

/**
 * A screenshot ready to upload: re-encoded as WebP (JPEG where WebP isn't
 * supported) at quality 0.85 with the long edge ≤ MAX_IMAGE_EDGE. Browsers
 * without canvas image support send the file as it is.
 */
export async function prepareScreenshot(file) {
  if (typeof createImageBitmap === 'function' && typeof document !== 'undefined') {
    let bitmap = null
    try {
      bitmap = await createImageBitmap(file)
      const { width, height } = fitWithin(bitmap.width, bitmap.height)
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (ctx) {
        ctx.drawImage(bitmap, 0, 0, width, height)
        const encode = (type) => new Promise((resolve) => canvas.toBlob(resolve, type, 0.85))
        let blob = await encode('image/webp')
        if (!blob || blob.type !== 'image/webp') blob = await encode('image/jpeg')
        if (blob) return { media_type: blob.type, data_base64: await blobToBase64(blob) }
      }
    } catch {
      // fall through: send the original file
    } finally {
      bitmap?.close?.()
    }
  }
  return readImageFile(file)
}

/** A dropped or pasted image file → the API's {media_type, data_base64}. */
export function readImageFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = String(reader.result || '')
      const comma = result.indexOf(',')
      resolve({ media_type: file.type, data_base64: result.slice(comma + 1) })
    }
    reader.onerror = () => reject(reader.error || new Error('read failed'))
    reader.readAsDataURL(file)
  })
}
