// Pure helpers for conflict-safe collaborative plan editing. No React, no I/O,
// so they are unit-testable and shared by the editor and its tests.

// Top-level selection keys we treat as independently mergeable sections. The
// server merges by top-level key too, so editing different sections never
// collides. Keys outside this list still round-trip (changedSections compares
// every key present), it just documents the shape.
export const SECTION_KEYS = [
  'flight', 'flights', 'hotel', 'activities', 'places_to_see', 'sim', 'tips',
  'getting_around', 'events', 'walking_tours', 'shopping', 'layovers',
  'place_facts', 'itinerary_slots', 'itinerary_notes', 'itinerary_edits',
  'itinerary_layout',
]

const norm = (v) => JSON.stringify(v ?? null)
const eq = (a, b) => norm(a) === norm(b)

/**
 * The top-level keys whose value in `current` differs from `base`, as a patch
 * object suitable for PUT `{sections}`. A key removed in `current` maps to
 * `null` (which the server clears). Returns `{}` when nothing changed.
 */
export function changedSections(base, current) {
  const out = {}
  const b = base || {}
  const c = current || {}
  for (const k of new Set([...Object.keys(b), ...Object.keys(c)])) {
    if (!eq(b[k], c[k])) out[k] = k in c ? c[k] : null
  }
  return out
}

/** True when `current` has no top-level change from `base`. */
export function isDirty(base, current) {
  return Object.keys(changedSections(base, current)).length > 0
}

/**
 * Rebase local edits onto the server's latest after a `409`: start from the
 * server's `serverSel`, then re-apply only the sections the user changed
 * (their edits win for the sections they touched; everyone else's untouched
 * sections are kept). Returns `{ selections, patch }` — `patch` is what to PUT.
 */
export function rebase(serverSel, base, mine) {
  const patch = changedSections(base, mine)
  return { selections: { ...(serverSel || {}), ...patch }, patch }
}

/** Build the vote map key for an item. */
export const voteKey = (kind, key) => `${kind}:${key}`
