import { useEffect, useMemo, useState } from 'react'
import { resolveAirportCodes } from '../services/api'
import { cityCache, isAirportCode } from '../utils/cityNames'

// code → city name, or null when the lookup found none or failed (the backend
// then names the city itself). One shared, process-wide cache: a code is looked
// up once and reused by every header and watch button. Item 6: resolution uses
// the backend's batch `/airports/resolve` (the same endpoint the Android app
// calls), so a whole route (origin + destinations) resolves in one request.
const known = cityCache
const pending = new Map()

function lookup(codes) {
  const need = codes.filter((c) => !known.has(c) && !pending.has(c))
  if (need.length) {
    const p = Promise.resolve()
      .then(() => resolveAirportCodes(need))
      .then(
        (map) => { need.forEach((c) => known.set(c, (map && map[c] && map[c].city) || null)) },
        () => { need.forEach((c) => known.set(c, null)) },
      )
      .finally(() => need.forEach((c) => pending.delete(c)))
    need.forEach((c) => pending.set(c, p))
  }
  return Promise.all([...new Set(codes)].map((c) => pending.get(c)).filter(Boolean))
}

/**
 * `name(value)` turning any airport code among `values` into its city
 * ("LIS" → "Lisbon", other text unchanged), or null while a code is still
 * being looked up (local airport data — no live price calls).
 */
export function useAirportCities(values) {
  const codes = [...new Set(values.filter(isAirportCode).map((v) => v.trim()))].sort()
  const key = codes.join(',')
  const ready = !key || codes.every((c) => known.has(c))
  const [, settled] = useState(0)
  useEffect(() => {
    if (ready) return undefined
    let live = true
    lookup(codes).then(() => { if (live) settled((n) => n + 1) })
    return () => { live = false }
  }, [key, ready])
  return useMemo(() => (ready
    ? (v) => (isAirportCode(v) && known.get(v.trim())) || v
    : null), [ready])
}
