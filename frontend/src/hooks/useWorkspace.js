import { useEffect } from 'react'
import { useClientConfig, featureOn } from './useClientConfig'

// Workspace v2 (the 4-tab results UI: Discover / Itinerary Studio / Logistics
// & Wallet / Deals & Budget) is on when the server enables it
// (`features.workspace_v2`) or this browser opted in with localStorage
// tp_workspace = "1". tp_workspace = "0" always turns it off. An older backend
// has no `features.workspace_v2`, so the classic Results page stays, whatever
// is stored. Both clients feature-detect the same flag (docs/Feature-Parity.md).
const OVERRIDE_KEY = 'tp_workspace'

function storedOverride() {
  try { return window.localStorage.getItem(OVERRIDE_KEY) } catch { return null }
}

/** -> {enabled, source: 'config'|'override'|'off'} */
export function workspaceState(config, override = storedOverride()) {
  const server = featureOn(config, 'workspace_v2')
  const enabled = (server || override === '1') && override !== '0'
  return { enabled, source: enabled ? (server ? 'config' : 'override') : 'off' }
}

let reported = false

function report(props) {
  import('../telemetry/client').then((m) => m.emit('workspace_shell', props)).catch(() => {})
}

export function useWorkspace() {
  const { config, loaded } = useClientConfig()
  const { enabled, source } = workspaceState(loaded ? config : {})

  // Once per page load, after /config has answered.
  useEffect(() => {
    if (!loaded || reported) return
    reported = true
    report({ enabled, source })
  }, [loaded, enabled, source])

  return { enabled, loaded }
}
