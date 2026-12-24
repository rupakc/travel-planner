// Pure helpers for whole-trip price watches (kind "trip"). A trip watch's
// components come from the server: subject.components (frozen at creation)
// and, per check, last_observation.breakdown — each row
// { id, type, group, label, live, price, currency, in_total, source,
//   status, unit_price?, unit?, previous_price?, delta?, link? }.
// Status: ok | unavailable | stale | error (live parts), estimate.
import i18n from '../i18n'
import { planCostDetail } from './planHelpers'
import { formatPrice } from './priceWatch'

const tt = (key, opts) => i18n.t(`alerts:${key}`, opts)

/** Stacked-bar groups, in order, with their (literal, Tailwind-safe) colours. */
const GROUPS = [
  { key: 'flights', color: 'bg-sky-500' },
  { key: 'stay', color: 'bg-purple-500' },
  { key: 'activities', color: 'bg-green-500' },
  { key: 'other', color: 'bg-pink-500' },
]
export const TRIP_GROUPS = GROUPS.map(g => ({ ...g, get label() { return tt(`trip.group.${g.key}`) } }))

const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

/** The watch's components as of its latest look (creation if none). */
export function tripRows(watch) {
  const rows = watch?.last_observation?.breakdown
  if (Array.isArray(rows) && rows.length) return rows
  return watch?.subject?.components || []
}

export const countsInTotal = (row) => row.in_total !== false && isNum(row.price)

/** The price of one component, in its own currency. */
export const rowPrice = (row) => formatPrice(row.price, row.currency || 'USD')

/** Share of the total per group (USD parts only), biggest first within order. */
export function groupTotals(rows) {
  const sums = Object.fromEntries(TRIP_GROUPS.map(g => [g.key, 0]))
  for (const r of rows || []) {
    if (!countsInTotal(r)) continue
    const key = r.group in sums ? r.group : 'other'
    sums[key] += r.price
  }
  const total = Object.values(sums).reduce((t, v) => t + v, 0)
  return TRIP_GROUPS
    .filter(g => sums[g.key] > 0)
    .map(g => ({ ...g, amount: sums[g.key], share: total > 0 ? sums[g.key] / total : 0 }))
}

export const percent = (share) => (share > 0 && share < 0.005 ? '<1%' : `${Math.round(share * 100)}%`)

/** Badge for one row: what kind of price it is and how fresh. */
export function rowBadge(row) {
  const badge = (key, tone) => ({ label: tt(`trip.badge.${key}`), tone, title: tt(`trip.badge.${key}Title`) })
  if (!row.live) return badge('estimate', 'slate')
  switch (row.status) {
    case 'unavailable': return badge('unavailable', 'amber')
    case 'error': return badge('notChecked', 'amber')
    case 'stale': return badge('stale', 'sky')
    default: return badge('live', 'emerald')
  }
}

const signed = (delta) => `${delta < 0 ? '−' : '+'}${formatPrice(Math.abs(delta))}`

const GROUP_WORDS = { flights: 'flights', stay: 'hotel', activities: 'activities', other: 'other' }
const groupWord = (g) => (g in GROUP_WORDS ? tt(`trip.groupWord.${g}`) : g)

/**
 * One line about the latest check: which live parts moved ("flights −$70,
 * hotel −$42"), or that nothing did; parts that couldn't be priced are
 * named. Null before the first re-check.
 */
export function whatChanged(watch) {
  const rows = watch?.last_observation?.breakdown
  if (!Array.isArray(rows) || (watch.check_count || 0) < 2) return null
  const byGroup = new Map()
  for (const r of rows) {
    if (!r.live || r.status !== 'ok' || !isNum(r.delta) || !countsInTotal(r)) continue
    byGroup.set(r.group, (byGroup.get(r.group) || 0) + r.delta)
  }
  const moves = [...byGroup.entries()]
    .filter(([, d]) => Math.round(d) !== 0)
    .sort((a, b) => a[1] - b[1])
    .map(([g, d]) => `${groupWord(g)} ${signed(d)}`)
  const missing = rows.filter(r => r.live && (r.status === 'unavailable' || r.status === 'error')).map(r => r.label)
  let text = moves.length ? tt('trip.lastCheck', { moves: moves.join(', ') }) : tt('trip.noMove')
  if (missing.length) text += ` ${tt('trip.couldntPrice', { list: missing.join(', ') })}`
  return text
}

export const liveCount = (rows) => (rows || []).filter(r => r.live).length
export const estimateCount = (rows) => (rows || []).filter(r => !r.live).length

/** "Watching · $2,140" for a trip watch (paused reads so). */
export function tripWatchingLabel(watch) {
  if (watch.status === 'paused') return tt('btn.watchPaused')
  const price = watch.last_price ?? watch.baseline_price
  return isNum(price) ? tt('btn.watchingPrice', { price: formatPrice(price) }) : tt('btn.watching')
}

/** A saved plan can be watched when it has an id and hasn't departed. */
export function isWatchablePlan(plan, now = new Date()) {
  const dep = plan?.search_data?.departure_date
  return !!plan?.id && !!dep && dep > now.toISOString().slice(0, 10)
}

/** A fresh search for the watched trip ("Re-plan"), from the live flight's
 * route when there is one; null without a route. */
export function tripReplanFare(watch) {
  const flight = (watch?.subject?.components || []).find(c => c.type === 'flight' && c.subject?.origin_label)
  return flight ? flight.subject : null
}

// ── Before watching / vs My Plan ─────────────────────────────────────────────

/**
 * The plan as a trip watch will count it before any live look. It is My
 * Plan's own cost (planCostDetail, the money ledger), because the server
 * prices a watch's estimates with the same ledger: one party, one room rule,
 * an AI-written fare and an activity price × travellers, a live fare as
 * read, a hotel rate × nights × rooms. So the preview, the watch's
 * estimates and the plan drawer show the same figures.
 *
 * Returns { parts, total, perPerson, unknown, party, assumptions,
 * byEstimates, allEstimates }: `parts` are the priced categories in the watch's order
 * ({ key, label, amount, tracked, cost }); `tracked` is true for the one
 * part we say up front is followed as something else (the cheapest fare on
 * the dates); `cost` is the planCostDetail part, for the "how it is counted"
 * phrase. `unknown` are the items with no price: named, never counted as 0.
 */
export function tripPreview(selections, searchData) {
  const sel = selections || {}
  const detail = planCostDetail(sel, searchData)
  const byKey = new Map(detail.parts.map(p => [p.key, p]))
  const legs = Array.isArray(sel.flights) ? sel.flights.length : 0
  const labels = {
    flights: tt('trip.group.flights'),
    hotel: tt('trip.partName.hotel'),
    activities: tt('trip.group.activities'),
    sim: tt('trip.partName.sim'),
  }
  const parts = ['flights', 'hotel', 'activities', 'sim']
    .filter(key => byKey.has(key))
    .map(key => ({
      key,
      label: labels[key],
      amount: byKey.get(key).amount,
      tracked: key === 'flights' && !!sel.flight && !legs,
      cost: byKey.get(key),
    }))
  return {
    parts,
    total: detail.total,
    perPerson: detail.perPerson,
    unknown: detail.unknown,
    party: detail.party,
    assumptions: detail.assumptions,
    byEstimates: detail.byEstimates,
    allEstimates: detail.allEstimates,
  }
}

/**
 * The parts of a watched trip that are in no total because they have
 * neither a live price nor an estimate (`subject.unpriced`, written by the
 * server), shaped like the ledger's `unknown` so planHelpers.unknownNames
 * can name them. Empty for a watch made before the server listed them.
 */
export function tripUnpriced(watch) {
  const rows = watch?.subject?.unpriced
  if (!Array.isArray(rows)) return []
  const kind = { flight: 'flight', hotel: 'hotel', activity: 'activity', other: 'sim' }
  return rows
    .filter(r => r && typeof r === 'object')
    .map(r => ({
      kind: kind[r.type] || 'activity',
      label: typeof r.label === 'string' ? r.label : '',
      reason: r.reason,
      // a city of a multi-city plan with no hotel: which stay it is, so it reads "stay in Rome"
      ...(typeof r.city === 'string' ? { city: r.city } : {}),
      ...(Number.isInteger(r.stop) ? { stop: r.stop } : {}),
      ...(Number.isInteger(r.visit) ? { visit: r.visit } : {}),
    }))
}

/** True when the watch's estimates were priced by the money ledger, as My Plan. */
export const usesLedger = (watch) => Number(watch?.subject?.ledger) >= 1

/**
 * Why the watched total isn't the My Plan total (`planTotal`), or null when
 * they agree (within $1) or there's nothing to compare. Estimates are
 * counted exactly as My Plan counts them, so only a live price can differ,
 * except in a watch started before that was so (no `subject.ledger`),
 * whose fare and hotel estimates were not yet for the whole party.
 */
export function totalDifference(watch, planTotal) {
  const watched = watch?.baseline_price
  if (!isNum(watched) || !isNum(planTotal) || planTotal <= 0) return null
  const delta = Math.round((watched - planTotal) * 100) / 100
  if (Math.abs(delta) < 1) return null
  const rows = watch.subject?.components || []
  const n = watch.subject?.travellers || 1
  const reasons = []
  if (rows.some(r => r.type === 'flight' && r.live)) reasons.push(tt('trip.reason.flight'))
  if (rows.some(r => r.type === 'hotel' && r.live)) reasons.push(tt('trip.reason.hotel'))
  if (rows.some(r => r.type === 'activity' && r.live)) reasons.push(tt('trip.reason.activityLive'))
  if (!usesLedger(watch) && n > 1 && rows.some(r => !r.live && (r.type === 'flight' || r.type === 'hotel'))) {
    reasons.push(tt('trip.reason.older'))
  }
  return { watched, plan: planTotal, delta, reasons }
}
