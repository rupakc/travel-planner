// Flight booking links for the Results page (contract C2): the "Book" button
// opens the flight's `booking_url` (a route + dates deep link, primary Google
// Flights) in a new tab, labelled with its provider, and a small "Compare on
// Skyscanner · Kayak" row lists the other `booking_links`. Only http(s) URLs
// are ever rendered; anything else is dropped. Every field is feature-detected
// so an older backend (no `booking_links`) renders exactly the Book link.
import { useTranslation } from 'react-i18next'
import { ExternalLink } from 'lucide-react'

// Brand names are not translated.
export const PROVIDER_LABELS = {
  google_flights: 'Google Flights',
  skyscanner: 'Skyscanner',
  kayak: 'Kayak',
}

// The URL as a string when it parses as an absolute http(s) URL, else null.
export function safeHttpUrl(u) {
  if (typeof u !== 'string') return null
  const s = u.trim()
  if (!/^https?:\/\//i.test(s)) return null
  try {
    const url = new URL(s)
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null
  } catch {
    return null
  }
}

// Which known provider a URL belongs to (by host), or null.
export function providerOfUrl(u) {
  const safe = safeHttpUrl(u)
  if (!safe) return null
  const { hostname, pathname } = new URL(safe)
  const host = hostname.toLowerCase().replace(/^www\./, '')
  // Brand + a real public suffix only (google.com, google.co.uk, kayak.com.au…),
  // so look-alikes such as google.com.evil.example are never labelled.
  const brand = (name) => new RegExp(`(^|\\.)${name}\\.(?:[a-z]{2,3}|(?:co|com|net)\\.[a-z]{2})$`).test(host)
  if (brand('google') && /^\/(travel\/)?flights/i.test(pathname)) return 'google_flights'
  if (brand('skyscanner')) return 'skyscanner'
  if (brand('kayak')) return 'kayak'
  return null
}

// Clean, de-duplicated list of the flight's alternative booking links.
export function flightBookingLinks(flight) {
  const raw = Array.isArray(flight?.booking_links) ? flight.booking_links : []
  const out = []
  const seen = new Set()
  for (const l of raw) {
    const url = safeHttpUrl(l?.url)
    if (!url || seen.has(url)) continue
    seen.add(url)
    const provider = typeof l.provider === 'string' && l.provider ? l.provider : providerOfUrl(url)
    const label = (typeof l.label === 'string' && l.label.trim()) || PROVIDER_LABELS[provider] || null
    if (!label) continue
    out.push({ provider, label, url })
  }
  return out
}

// The primary booking target: `booking_url`, else (older/odd payloads) the
// first safe Google Flights entry of `booking_links`. Null when none is safe.
export function primaryBooking(flight) {
  const links = flightBookingLinks(flight)
  const direct = safeHttpUrl(flight?.booking_url)
  const url = direct || links.find(l => l.provider === 'google_flights')?.url || null
  if (!url) return null
  const provider = providerOfUrl(url) || links.find(l => l.url === url)?.provider || null
  const label = links.find(l => l.url === url)?.label || PROVIDER_LABELS[provider] || null
  return { url, provider, label }
}

const stop = (e) => e.stopPropagation()

// "Book" (or a custom label) + "on Google Flights". `variant="icon"` renders a
// compact icon-only link for the table layout.
export function FlightBookButton({ flight, tid, label, variant = 'text' }) {
  const { t } = useTranslation('results')
  const primary = primaryBooking(flight)
  if (!primary) return null
  const text = label || t('flights.book')
  const aria = primary.label ? t('flightLinks.bookOnAria', { provider: primary.label }) : text
  if (variant === 'icon') {
    return (
      <a href={primary.url} target="_blank" rel="noopener noreferrer" onClick={stop} data-tid={tid}
        aria-label={aria} title={aria} className="text-teal-500 hover:text-teal-700">
        <ExternalLink size={13} aria-hidden="true" />
      </a>
    )
  }
  return (
    <a href={primary.url} target="_blank" rel="noopener noreferrer" onClick={stop} data-tid={tid}
      aria-label={aria}
      className="inline-flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500">
      <ExternalLink size={11} aria-hidden="true" />
      <span>{text}</span>
      {primary.label && <span className="font-normal text-gray-400">{t('flightLinks.onProvider', { provider: primary.label })}</span>}
    </a>
  )
}

// "Compare on Skyscanner · Kayak" — every safe booking link except the one
// the Book button already opens. Nothing when there is nothing else.
export function FlightCompareLinks({ flight, tid = 'results.flight.compare' }) {
  const { t } = useTranslation('results')
  const primary = primaryBooking(flight)
  const others = flightBookingLinks(flight).filter(l =>
    l.url !== primary?.url && !(primary?.provider && l.provider === primary.provider))
  if (!others.length) return null
  return (
    <span className="inline-flex items-center gap-1 flex-wrap text-[11px] text-gray-400">
      <span>{t('flightLinks.compareOn')}</span>
      {others.map((l, i) => (
        <span key={l.url} className="inline-flex items-center gap-1">
          {i > 0 && <span aria-hidden="true">·</span>}
          <a href={l.url} target="_blank" rel="noopener noreferrer" onClick={stop} data-tid={tid}
            aria-label={t('flightLinks.compareOnAria', { provider: l.label })}
            className="text-sky-600 hover:text-sky-800 hover:underline font-medium rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
            {l.label}
          </a>
        </span>
      ))}
    </span>
  )
}
