import { useClientConfig } from './useClientConfig'

// Price alerts 2.0 (story, drop moment, savings, one-tap watch, prefs) is on
// when the server has the alerts API (`alerts_api === 2`) and either enables
// the UI (`price_alerts_v2`) or this browser opted in with localStorage
// tp_alerts2 = "1". tp_alerts2 = "0" always turns it off. An older backend has
// no alerts API, so the classic page stays, whatever is stored.
//
// Discovery is feature-detected: a newer backend sends a dedicated top-level
// `config.alerts` block ({api, price_alerts_v2, live_prices, kinds,
// create_requires_live_prices}); an older one has only the scalar
// `features.{alerts_api, price_alerts_v2, live_prices}` flags. We read the
// block when present and fall back to the flags otherwise, so the SPA works
// against either backend. `live_prices` gates only creating a watch (one-tap /
// suggestions); browse / list / manage / story / savings / preferences work
// without a key, so the whole feature is never hidden for a missing key.
const OVERRIDE_KEY = 'tp_alerts2'
const ALL_KINDS = ['flight', 'hotel', 'activity', 'trip']

function storedOverride() {
  try { return window.localStorage.getItem(OVERRIDE_KEY) } catch { return null }
}

/** -> {on, livePrices, canCreate, kinds, source: 'config'|'override'|'off'} */
export function alertsV2State(config, override = storedOverride()) {
  const block = config?.alerts && typeof config.alerts === 'object' ? config.alerts : null
  const feat = config?.features || {}
  // Prefer the dedicated block; fall back to the legacy scalar flags.
  const apiVersion = block?.api ?? feat.alerts_api
  const serverEnabled = (block?.price_alerts_v2 ?? feat.price_alerts_v2) === true
  const livePricesCfg = (block?.live_prices ?? feat.live_prices) === true
  // Defaults true (and is true from the current backend): when a backend ever
  // says false, creating a watch no longer needs a live-price key.
  const createNeedsLive = block?.create_requires_live_prices !== false
  const kinds = Array.isArray(block?.kinds) && block.kinds.length ? block.kinds : ALL_KINDS

  const api = apiVersion === 2
  const on = api && (serverEnabled || override === '1') && override !== '0'
  const livePrices = on && livePricesCfg
  return {
    on,
    livePrices,
    // Whether a *new* watch can be created right now (the only thing a missing
    // SerpAPI key blocks). Read / manage never depend on this.
    canCreate: on && (livePrices || !createNeedsLive),
    kinds,
    source: on ? (serverEnabled ? 'config' : 'override') : 'off',
  }
}

export function useAlertsV2() {
  const { config, loaded } = useClientConfig()
  return alertsV2State(loaded ? config : {})
}
