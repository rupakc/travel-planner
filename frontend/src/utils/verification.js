// Helpers for the source-verification labels on search results.
import i18n from '../i18n'

const EVIDENCE_KEYS = ['link_verified', 'link_checked']
// Per-item verification evidence is live to this search; a saved plan or share
// must not keep a stale "Verified"/"Checking…" chip, so it is stripped too.
const ITEM_EVIDENCE_KEYS = [...EVIDENCE_KEYS, 'verification']

// Clear a still-pending item chip (from mark_pending) so it never spins forever.
function clearItemPending(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) return item
  if (item.verification?.pending !== true) return item
  return { ...item, verification: { ...item.verification, pending: false } }
}

// Clear every item-level pending chip inside one section (its results list and
// any flight legs). Returns the same object when nothing changed.
function clearSectionItemPending(section) {
  if (!section || typeof section !== 'object') return section
  let changed = false
  const mapList = (list) => {
    if (!Array.isArray(list)) return list
    const next = list.map((it) => {
      const cleared = clearItemPending(it)
      if (cleared !== it) changed = true
      return cleared
    })
    return changed ? next : list
  }
  const results = mapList(section.results)
  let legs = section.legs
  if (Array.isArray(section.legs)) {
    legs = section.legs.map((leg) => {
      if (!leg || typeof leg !== 'object') return leg
      const lr = mapList(leg.results)
      return lr === leg.results ? leg : { ...leg, results: lr }
    })
  }
  if (!changed) return section
  return { ...section, results, legs }
}

// The stream ended (or the client gave up) while some sections were still
// awaiting URL enrichment or background verification: resolve their chips
// (section-level and per-item) instead of spinning forever.
// Returns a new results object; untouched sections keep their identity.
export function clearPendingVerification(results) {
  if (!results || typeof results !== 'object') return results
  let changed = false
  const next = { ...results }
  for (const [key, section] of Object.entries(results)) {
    let updated = section
    const v = section && typeof section === 'object' ? section.verification : null
    if (v?.pending === true) {
      updated = { ...updated, verification: { ...v, pending: false, summary: i18n.t('misc:verification.gaveUp') } }
    }
    updated = clearSectionItemPending(updated)
    if (updated !== section) {
      next[key] = updated
      changed = true
    }
  }
  return changed ? next : results
}

function stripItem(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) return item
  if (!ITEM_EVIDENCE_KEYS.some((k) => k in item)) return item
  const copy = { ...item }
  for (const k of ITEM_EVIDENCE_KEYS) delete copy[k]
  return copy
}

// Saved plans store the chosen items, not this search's live link evidence.
export function stripLinkEvidence(selections) {
  if (!selections || typeof selections !== 'object') return selections
  const out = {}
  for (const [key, value] of Object.entries(selections)) {
    out[key] = Array.isArray(value) ? value.map(stripItem) : stripItem(value)
  }
  return out
}
