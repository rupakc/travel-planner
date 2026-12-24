// Airport codes → city names for price watches. The search form stores the
// destination as an airport code ("LIS"); watch subjects, their copy and the
// Google queries behind them need the city ("Lisbon").

/** An ALL-CAPS three-letter airport code ("LIS"), as the search form stores. */
export const isAirportCode = (v) => typeof v === 'string' && /^[A-Z]{3}$/.test(v.trim())

/** The city `/airports/search` rows give `code`, or null. */
export function cityForCode(code, rows) {
  const row = (rows || []).find(r => r?.iata_code === code)
  return row?.city || null
}

/** `sd` with its destination and multi-city legs named by `name` (code → city). */
export function withCityNames(sd, name) {
  if (!sd) return sd
  const out = { ...sd }
  if ('destination' in sd) out.destination = name(sd.destination)
  if (Array.isArray(sd.destinations)) out.destinations = sd.destinations.map(name)
  return out
}

// Airport code → city, as looked up so far in this browser session
// (hooks/useAirportCities fills it; null = looked up and not found). Kept
// here, free of React and of the network, so pure helpers can read it.
export const cityCache = new Map()

/** The city already looked up for an airport code, else null (never a lookup). */
export function cachedCityName(value) {
  return (isAirportCode(value) && cityCache.get(value.trim())) || null
}

/** `value` named as its city when it is an airport code already looked up, else unchanged. */
export const cachedOrSame = (value) => cachedCityName(value) || value
