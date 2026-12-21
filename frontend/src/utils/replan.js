// Re-plan patches (CONTRACTS C1/C7): the Carbon planner and Trip Optimization
// re-run the search with a few extra request fields. This keeps only the
// known C1 keys, in the shapes the backend accepts, so a stray field can never
// turn a re-plan into a 422 (an older backend ignores unknown fields).

export const REPLAN_KEYS = ['carbon_target_kg', 'carbon_targets', 'carbon_appetite', 'optimizations', 'trip_type']
export const MAX_OPTIMIZATIONS = 12
const TARGET_KEYS = ['flights', 'stays', 'transport', 'activities', 'food']

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v, cap) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, cap) : null)

function cleanTargets(v) {
  if (v == null) return null
  if (typeof v !== 'object' || Array.isArray(v)) return undefined
  const out = {}
  for (const k of TARGET_KEYS) {
    const n = num(v[k])
    if (n != null && n >= 0) out[k] = n
  }
  return Object.keys(out).length ? out : null
}

function cleanOptimizations(v) {
  if (v == null) return null
  if (!Array.isArray(v)) return undefined
  const out = []
  for (const o of v) {
    const title = str(o?.title, 300)
    if (!title) continue
    out.push({
      id: str(o.id, 120) || '',
      title,
      detail: str(o.detail, 1000),
      category: str(o.category, 60),
    })
    if (out.length >= MAX_OPTIMIZATIONS) break
  }
  return out.length ? out : null
}

/** The C1 keys of `patch`, validated; invalid values are dropped. */
export function cleanReplanPatch(patch) {
  const out = {}
  if (!patch || typeof patch !== 'object') return out
  if ('carbon_target_kg' in patch) {
    const n = num(patch.carbon_target_kg)
    if (patch.carbon_target_kg === null) out.carbon_target_kg = null
    else if (n != null && n >= 0) out.carbon_target_kg = n
  }
  if ('carbon_targets' in patch) {
    const t = cleanTargets(patch.carbon_targets)
    if (t !== undefined) out.carbon_targets = t
  }
  if ('carbon_appetite' in patch) {
    const n = num(patch.carbon_appetite)
    if (n != null) out.carbon_appetite = Math.min(1, Math.max(0, n))
  }
  if ('optimizations' in patch) {
    const o = cleanOptimizations(patch.optimizations)
    if (o !== undefined) out.optimizations = o
  }
  if (patch.trip_type === 'one_way' || patch.trip_type === 'round_trip') out.trip_type = patch.trip_type
  return out
}

/**
 * The search request for a re-plan: the current one with the patch's C1 keys
 * on top. Earlier re-plan fields stay unless the patch replaces them, so a
 * carbon re-plan keeps the optimizations picked before and vice versa.
 */
export function mergeReplanPatch(searchData, patch) {
  return { ...(searchData || {}), ...cleanReplanPatch(patch) }
}
