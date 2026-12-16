// Parameterized booking deep-links.
//
// These are unauthenticated, public "pre-filled search" URLs (not affiliate or
// transactional links): they open the provider's own search already filled in
// with the trip's parameters, so the user doesn't re-type dates, cities and
// traveller counts across tabs. Pure functions, no network, no dependencies.
//
// Where a provider's exact machine-readable query format is brittle (Google
// Flights' `tfs` blob), we use the stable human-readable text-query form
// instead. Provider names ("Google Flights") are brand identifiers, not UI
// copy, so this module intentionally has no i18n strings.

const enc = encodeURIComponent

/** ISO `YYYY-MM-DD` -> `YYMMDD` (Skyscanner's path format). null if unparseable. */
function toYYMMDD(iso) {
  if (typeof iso !== 'string') return null
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso.trim())
  if (!m) return null
  return m[1].slice(2) + m[2] + m[3]
}

/** Google Flights, as a stable text query. Requires origin, destination, departureDate. */
export function googleFlightsUrl({ origin, destination, departureDate, returnDate, adults = 1 } = {}) {
  if (!origin || !destination || !departureDate) return null
  let q = `Flights from ${origin} to ${destination} on ${departureDate}`
  if (returnDate) q += ` returning ${returnDate}`
  if (adults && adults > 1) q += ` for ${adults} adults`
  return `https://www.google.com/travel/flights?q=${enc(q)}`
}

/** Skyscanner flights, path form with IATA codes + YYMMDD dates. Requires origin, destination, departureDate. */
export function skyscannerFlightsUrl({ origin, destination, departureDate, returnDate } = {}) {
  if (!origin || !destination || !departureDate) return null
  const dep = toYYMMDD(departureDate)
  if (!dep) return null
  const o = enc(String(origin).toLowerCase())
  const d = enc(String(destination).toLowerCase())
  const ret = toYYMMDD(returnDate)
  return `https://www.skyscanner.net/transport/flights/${o}/${d}/${dep}/${ret ? `${ret}/` : ''}`
}

/** Booking.com hotel search, pre-filled. Requires city, checkIn, checkOut. */
export function bookingHotelsUrl({ city, checkIn, checkOut, adults = 2, rooms = 1, children = 0 } = {}) {
  if (!city || !checkIn || !checkOut) return null
  const params = [
    `ss=${enc(city)}`,
    `checkin=${enc(checkIn)}`,
    `checkout=${enc(checkOut)}`,
    `group_adults=${enc(String(adults))}`,
    `no_rooms=${enc(String(rooms))}`,
    `group_children=${enc(String(children))}`,
  ]
  return `https://www.booking.com/searchresults.html?${params.join('&')}`
}

/** Viator activity search. Requires a non-empty query. */
export function viatorUrl({ query } = {}) {
  if (!query || !String(query).trim()) return null
  return `https://www.viator.com/search/${enc(String(query).trim())}`
}

/**
 * Build the set of applicable booking links for a trip, each
 * `{ provider, kind, label, url }`. A link is included only when its required
 * inputs are present, so callers can render whatever applies.
 */
export function bookingLinks(trip = {}) {
  const { origin, destination, departureDate, returnDate, adults, children, rooms, city } = trip
  const out = []
  const gf = googleFlightsUrl({ origin, destination, departureDate, returnDate, adults })
  if (gf) out.push({ provider: 'google_flights', kind: 'flights', label: 'Google Flights', url: gf })
  const sky = skyscannerFlightsUrl({ origin, destination, departureDate, returnDate })
  if (sky) out.push({ provider: 'skyscanner', kind: 'flights', label: 'Skyscanner', url: sky })
  const hotelCity = city || destination
  const bk = bookingHotelsUrl({ city: hotelCity, checkIn: departureDate, checkOut: returnDate, adults, rooms, children })
  if (bk) out.push({ provider: 'booking', kind: 'hotels', label: 'Booking.com', url: bk })
  const via = viatorUrl({ query: city || destination })
  if (via) out.push({ provider: 'viator', kind: 'activities', label: 'Viator', url: via })
  return out
}
