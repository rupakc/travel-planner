import { useEffect, useMemo, useState } from 'react'
import { useClientConfig } from './useClientConfig'
import { resolveMapTiles } from '../utils/mapTiles'

// How long a map waits for the first /config answer before drawing the
// OpenStreetMap fallback (the configured tiles still swap in when it lands).
export const CONFIG_WAIT_MS = 2000

/**
 * The map tiles every Leaflet map draws: the `map` block of /api/config
 * (English labels, Google-Maps-like look), else OpenStreetMap.
 *
 * `ready` is false only until the first /config answer of the page load
 * (usually long done before any map mounts) or CONFIG_WAIT_MS, whichever comes
 * first: maps hold their tile layer until then, so they do not fetch OSM tiles
 * only to swap them a moment later, yet never stay blank on a slow network.
 */
export function useMapTiles() {
  const { config, loaded } = useClientConfig()
  const [waited, setWaited] = useState(false)
  useEffect(() => {
    if (loaded) return undefined
    const id = setTimeout(() => setWaited(true), CONFIG_WAIT_MS)
    return () => clearTimeout(id)
  }, [loaded])
  const tiles = useMemo(() => resolveMapTiles(config), [config])
  return { tiles, ready: !!loaded || waited }
}
