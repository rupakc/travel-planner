// What this browser keeps about the signed-in person, and how it goes away.
//
// Everything the app stores is somebody's data unless its key is listed here,
// so a key added later is deleted on sign-out by default.
const DEVICE_KEYS = new Set([
  'tp_token', // AuthContext owns it
  'tp_data_owner',
  // how this browser shows the app
  'tp_lang', 'tp_theme', 'tp_workspace_tab', 'tp_recent_searches_open',
  // this browser's answers to the consent and notification questions
  'tp_consent', 'tp_anon', 'tp_alert_permission_asked',
  // the server's settings, and this browser's opt-ins
  'tp_config_cache', 'tp_alerts2', 'tp_journey', 'tp_workspace', 'tp_offline_db',
  // a sign-in that is under way
  'tp_oauth_method',
])
const OURS = /^(tp_|packing_|chat_history_)/
const OWNER_KEY = 'tp_data_owner'

const listeners = new Set()

/** Runs `fn` when the signed-in person's data must go (module-level caches). */
export function onUserDataCleared(fn) {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

function clearStore(getStore) {
  try {
    const store = getStore()
    const keys = Array.from({ length: store.length }, (_, i) => store.key(i))
    for (const key of keys) {
      if (key && OURS.test(key) && !DEVICE_KEYS.has(key)) store.removeItem(key)
    }
  } catch { /* storage blocked */ }
}

/** Empties the in-memory caches (any sign-out, or another person signing in). */
export function clearUserMemory() {
  for (const fn of [...listeners]) {
    try { fn() } catch { /* the others still run */ }
  }
}

/** Deletes what only this tab holds: another tab has signed somebody else in. */
export function clearTabData() {
  clearUserMemory()
  clearStore(() => window.sessionStorage)
}

/** Deletes the person's data from memory, localStorage and sessionStorage. */
export function clearUserData() {
  clearTabData()
  clearStore(() => window.localStorage)
  try { window.localStorage.removeItem(OWNER_KEY) } catch { /* storage blocked */ }
}

/** Whose data this browser holds: a user id, or null. */
export function dataOwner() {
  try { return window.localStorage.getItem(OWNER_KEY) } catch { return null }
}

export function setDataOwner(userId) {
  if (userId === null || userId === undefined) return
  try { window.localStorage.setItem(OWNER_KEY, String(userId)) } catch { /* storage blocked */ }
}
