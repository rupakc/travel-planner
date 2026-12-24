// Pure helpers for the Carbon planner (#8, CONTRACTS C1/C6): per-category
// CO₂e targets set with sliders under the trip's carbon footprint, turned into
// a re-plan patch for the search request (`carbon_target_kg`,
// `carbon_targets`, `carbon_appetite`). No network, no React.
//
// Each category's target lives inside a realistic range [min, current]:
//   - current: the category's kg in the POST /api/carbon/trip answer;
//   - min: the answer's additive `targets_hint.categories[i].floor_kg` when
//     present (clamped to [0, current]); an older backend sends no hint, so
//     min falls back to 30 % of current. The hint also brings `target_key`,
//     `levers` (ways to get there: {code, label, kg_after, saving_kg}) and an
//     optional `note_code` (e.g. hotel_country_average: floor == current).
// Targets are stored as a position 0..1 inside that range (1 = current), so a
// refreshed footprint (results still streaming, diet changed) keeps the
// traveller's choices in proportion instead of snapping back.

/** Footprint category key → carbon_targets key (C1). */
export const TARGET_KEY = {
  flights: 'flights',
  stays: 'stays',
  ground: 'transport',
  activities: 'activities',
  food: 'food',
}
export const PLANNER_ORDER = ['flights', 'stays', 'ground', 'activities', 'food']
/** Lower end of a category's range when the backend sends no hint. */
export const FALLBACK_MIN_SHARE = 0.3
/** Below this reduction a re-plan would change nothing worth a new search. */
export const MIN_REDUCTION = 0.01
/** A cut this large (or more) maps to carbon_appetite 0 (same as the backend). */
export const FULL_CUT = 0.45
/** The search's appetite when it has none (C1 default). */
export const DEFAULT_APPETITE = 0.5

const finite = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)) ? Number(v) : null))
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
const round1 = (n) => Math.round(n * 10) / 10

function hintFor(hint, key) {
  const list = Array.isArray(hint?.categories) ? hint.categories : []
  const h = list.find((x) => x && typeof x === 'object' && x.key === key)
  return h || null
}
/**
 * The planner's categories from a carbon answer: those with emissions,
 * in a fixed order, each `{key, targetKey, current, min, hinted, levers,
 * noteCode}`.
 */
export function plannerCategories(data) {
  const cats = Array.isArray(data?.categories) ? data.categories : []
  const out = []
  for (const key of PLANNER_ORDER) {
    const c = cats.find((x) => x && x.key === key)
    const current = finite(c?.kg)
    if (current == null || current <= 0) continue
    const h = hintFor(data?.targets_hint, key)
    const floor = finite(h?.floor_kg)
    const hinted = floor != null && floor >= 0 ? clamp(floor, 0, current) : null
    const levers = (Array.isArray(h?.levers) ? h.levers : [])
      .filter((l) => l && typeof l === 'object' && typeof l.label === 'string' && l.label.trim())
      .map((l) => ({ code: String(l.code || ''), label: l.label.trim(), saving_kg: finite(l.saving_kg), kg_after: finite(l.kg_after), params: l.params && typeof l.params === 'object' ? l.params : {} }))
    out.push({
      key,
      targetKey: typeof h?.target_key === 'string' && h.target_key ? h.target_key : TARGET_KEY[key],
      current,
      min: hinted ?? round1(current * FALLBACK_MIN_SHARE),
      hinted: hinted != null,
      levers,
      noteCode: typeof h?.note_code === 'string' ? h.note_code : null,
    })
  }
  return out
}

const posOf = (pos, key) => clamp(finite(pos?.[key]) ?? 1, 0, 1)

/** kg target of one category at a position. */
export const targetAt = (cat, p) => cat.min + clamp(p, 0, 1) * (cat.current - cat.min)

/** `{key: kg}` targets for every category. */
export function targetsFor(cats, pos) {
  return Object.fromEntries(cats.map((c) => [c.key, targetAt(c, posOf(pos, c.key))]))
}

export const sumOf = (cats, field) => cats.reduce((s, c) => s + c[field], 0)

/** Position for a slider value in kg (a zero-width range stays at 1). */
export function positionFor(cat, kg) {
  const span = cat.current - cat.min
  return span > 0 ? clamp((kg - cat.min) / span, 0, 1) : 1
}

/**
 * New positions after the whole-trip slider moves to `total` kg. Keeps the
 * shape of the traveller's per-category choices: going down, every
 * category's room above its minimum shrinks by the same factor; going up,
 * every category's gap below its current estimate shrinks by the same factor.
 */
export function positionsForTotal(cats, pos, total) {
  const sumMin = sumOf(cats, 'min')
  const sumCur = sumOf(cats, 'current')
  const T = clamp(total, sumMin, sumCur)
  const now = targetsFor(cats, pos)
  const sumNow = cats.reduce((s, c) => s + now[c.key], 0)
  const next = {}
  for (const c of cats) {
    let kg
    if (T <= sumNow) {
      const room = sumNow - sumMin
      kg = room > 0 ? c.min + (now[c.key] - c.min) * ((T - sumMin) / room) : c.min
    } else {
      const gap = sumCur - sumNow
      kg = gap > 0 ? c.current - (c.current - now[c.key]) * ((sumCur - T) / gap) : c.current
    }
    next[c.key] = positionFor(c, kg)
  }
  return next
}

/** Fractional reduction of `target` against `current` (0 when none). */
export const reductionOf = (current, target) => (current > 0 ? clamp((current - target) / current, 0, 1) : 0)

/**
 * carbon_appetite for a re-plan. The backend's formula: clamp(1 − cut/0.45,
 * 0, 1) where cut is the fractional reduction (a 45 % cut or more → 0). A
 * valid `suggested` value wins over the local formula when a caller passes
 * one; the Carbon planner does not (the answer's `suggested_appetite` belongs
 * to the target the request carried, not to where the sliders are now). A
 * re-plan never loosens the traveller's
 * preference: the result is at most the search's current appetite (`base`,
 * 0.5 when absent).
 */
export function appetiteFor(reduction, { suggested, base } = {}) {
  const s = finite(suggested)
  const fromCut = s != null && s >= 0 && s <= 1 ? s : clamp(1 - clamp(reduction, 0, 1) / FULL_CUT, 0, 1)
  const b = finite(base)
  const cap = b != null && b >= 0 && b <= 1 ? b : DEFAULT_APPETITE
  return Math.round(Math.min(cap, fromCut) * 100) / 100
}

/** "low" | "balanced" | "flexible" (C1 bands). */
export const appetiteBand = (a) => (a < 0.34 ? 'low' : a < 0.67 ? 'balanced' : 'flexible')

/**
 * The C1 patch for a re-plan: `carbon_target_kg` (whole trip, kg),
 * `carbon_targets` (`{flights, stays, transport, activities, food}` kg, only
 * categories with emissions) and `carbon_appetite`.
 */
export function replanPatch(cats, pos, { suggested, base } = {}) {
  const targets = targetsFor(cats, pos)
  const total = cats.reduce((s, c) => s + targets[c.key], 0)
  const reduction = reductionOf(sumOf(cats, 'current'), total)
  return {
    carbon_target_kg: Math.round(total),
    carbon_targets: Object.fromEntries(cats.map((c) => [c.targetKey, round1(targets[c.key])])),
    carbon_appetite: appetiteFor(reduction, { suggested, base }),
  }
}
