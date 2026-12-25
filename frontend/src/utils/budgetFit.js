// Results within the budget: does ONE item, by itself, cost the party more
// than the whole trip budget?
//
// A mirror of backend/app/services/budget_fit.py (`judge`), checked against
// the same hand-worked cases (backend/tests/fixtures/budget_fit/cases.json).
// The server writes its verdict on every item (`budget_fit`: within / over /
// unknown); a server that does not send one is an older server, and then the
// verdict is worked out here with the same money arithmetic
// (utils/tripCost.js), so the default view is the same either way.
//
// "over" is certain whatever else is picked: the item alone is dearer than
// the whole budget. An item without a usable price is "unknown": it is never
// over and never hidden. Without a budget nothing is judged at all.

import { defaultRooms, fareForParty, hotelStop, partySize, perPersonForParty, positiveAmount, stayForParty, stopNights, toCents, tripNights, tripStops } from './tripCost'
import { cachedCityName } from './cityNames'
import { sameFlight } from './planHelpers'

/** Results sections that are judged, and the kind of item each one lists. */
export const BUDGET_KINDS = {
  flights: 'flight',
  hotels: 'hotel',
  activities: 'activity',
  places_to_see: 'place',
  events: 'event',
}
const VERDICTS = new Set(['within', 'over', 'unknown'])
// How many of the cheapest items stay on screen when not one fits
export const CHEAPEST_SHOWN = 3

const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)

const FREE = /^free\b/i
// "$30", "$30-80", "from $30", "~$1,200.50": US dollars only, at the start
const USD_FROM = /^(?:from\s+|~\s*)?(?:US)?\$\s?([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]{1,2})?(?![0-9.,kKmM])/i

/**
 * The cheapest ticket an event's `price` text states, in USD per person:
 * 0 for "Free…", the first figure of "$30-80" or "from $30"; null for
 * anything else ("Varies", "€30", a number): unknown, never 0.
 */
export function eventPriceFloor(text) {
  if (typeof text !== 'string') return null
  const s = text.trim()
  if (!s || s.length > 80) return null
  if (FREE.test(s)) return 0
  const m = USD_FROM.exec(s)
  if (!m) return null
  return Number(m[1].replace(/,/g, '') + (m[2] || ''))
}

/** The budget a search carries (a positive amount), else null. */
export const budgetOf = (search) => positiveAmount(search?.budget_usd)

const isMultiCity = (search) => Array.isArray(search?.destinations) && search.destinations.length >= 2

/**
 * The nights the party would spend in this hotel, or null when that cannot
 * be told: a multi-city trip splits its nights between the cities.
 */
export function hotelNights(hotel, search) {
  return isMultiCity(search) ? null : tripNights(search)
}

/** What ONE item costs the whole party in dollars, or null when unknown. */
export function itemPartyCost(kind, item, search) {
  if (!isObj(item)) return null
  const travellers = partySize(search).travellers
  if (kind === 'flight') return fareForParty(item, travellers)
  if (kind === 'hotel') {
    const rooms = defaultRooms(travellers)
    const stops = tripStops(search)
    if (stops) {
      // Multi-city: price the hotel for its OWN city's nights (the stop it
      // names, by a city already looked up, or the stop_index the server
      // wrote), so the budget filter judges a per-city stay, not the whole
      // trip. A hotel in no city of the trip stays unknown.
      const at = hotelStop(item, stops, stops.map(cachedCityName))
      if (!Number.isInteger(at)) return null
      const per = stopNights(search)
      const nights = per && per[at] >= 1 ? per[at] : null
      return nights === null ? null : stayForParty(item, nights, rooms)
    }
    const nights = hotelNights(item, search)
    return nights === null ? null : stayForParty(item, nights, rooms)
  }
  if (kind === 'activity') return perPersonForParty(item.price_usd, travellers)
  if (kind === 'place') return perPersonForParty(item.admission_fee_usd, travellers)
  if (kind === 'event') {
    const floor = eventPriceFloor(item.price)
    return floor === null ? null : perPersonForParty(floor, travellers)
  }
  return null
}

/**
 * `{ fit, cost }` of one item against the search's budget, worked out here;
 * null without a budget. `fit` is 'over' only when the item alone costs more
 * than the whole budget, 'unknown' (cost null) without a usable price.
 */
export function judgeItem(kind, item, search) {
  const budget = budgetOf(search)
  if (budget === null) return null
  const cost = itemPartyCost(kind, item, search)
  if (cost === null) return { fit: 'unknown', cost: null }
  return { fit: toCents(cost) > toCents(budget) ? 'over' : 'within', cost }
}

/**
 * The verdict to act on: the server's own (`budget_fit` on the item) when it
 * sent one, else ours. Null without a budget: then nothing is ever hidden.
 */
export function budgetFitOf(kind, item, search) {
  if (budgetOf(search) === null || !isObj(item)) return null
  if (VERDICTS.has(item.budget_fit)) {
    const cost = typeof item.budget_fit_cost === 'number' && Number.isFinite(item.budget_fit_cost) ? item.budget_fit_cost : null
    return { fit: item.budget_fit, cost: cost ?? itemPartyCost(kind, item, search) }
  }
  return judgeItem(kind, item, search)
}

/** True when the item is in My Plan (such an item is never hidden). */
export function inPlan(kind, item, selections) {
  const sel = selections || {}
  const named = (list) => Array.isArray(list) && list.some((x) => x?.name === item?.name)
  if (kind === 'flight') {
    const one = sel.flight
    if (one && (one === item || sameFlight(one, item))) return true
    return Array.isArray(sel.flights) && sel.flights.some((x) => sameFlight(x, item))
  }
  if (kind === 'hotel') return !!sel.hotel && sel.hotel.name === item?.name
  if (kind === 'activity') return named(sel.activities)
  if (kind === 'place') return named(sel.places_to_see)
  if (kind === 'event') return named(sel.events)
  return false
}

// The traveller asked for these by name (places from an imported link)
const askedFor = (item) => item?.from_link === true

/**
 * Splits one list for the default view.
 *
 * `shown` keeps the list's order. An item is hidden only when it is over the
 * whole budget, is not in My Plan, was not asked for by name, and the
 * traveller has not asked to see everything (`revealed`). When not one priced
 * item fits (`allOver`), the cheapest few stay on screen instead of an empty
 * list. Returns `{ shown, hidden, over, allOver }`: `over` counts every item
 * over the budget (hidden or not), `hidden` those not on screen.
 */
export function splitByBudget(kind, items, search, { selections = null, revealed = false } = {}) {
  const list = Array.isArray(items) ? items : []
  if (budgetOf(search) === null) return { shown: list, hidden: 0, over: 0, allOver: false }
  const rows = list.map((item) => ({ item, verdict: budgetFitOf(kind, item, search) }))
  const isOver = (r) => r.verdict?.fit === 'over'
  const over = rows.filter(isOver)
  if (!over.length) return { shown: list, hidden: 0, over: 0, allOver: false }
  const allOver = over.length === rows.filter((r) => isObj(r.item)).length
  if (revealed) return { shown: list, hidden: 0, over: over.length, allOver }
  const keep = new Set()
  if (allOver) {
    over
      .map((r, i) => ({ r, i }))
      .sort((a, b) => (a.r.verdict.cost ?? Infinity) - (b.r.verdict.cost ?? Infinity) || a.i - b.i)
      .slice(0, CHEAPEST_SHOWN)
      .forEach(({ r }) => keep.add(r.item))
  }
  const shown = rows.filter((r) => !isOver(r) || keep.has(r.item) || inPlan(kind, r.item, selections) || askedFor(r.item)).map((r) => r.item)
  return { shown, hidden: list.length - shown.length, over: over.length, allOver }
}

function mapLists(section, data, fn) {
  if (!isObj(data) || data.error) return data
  let out = data
  if (Array.isArray(data.results)) out = { ...out, results: fn(data.results) }
  if (section === 'flights' && Array.isArray(data.legs) && data.legs.length) {
    out = { ...out, legs: data.legs.map((leg) => (isObj(leg) && Array.isArray(leg.results) ? { ...leg, results: fn(leg.results) } : leg)) }
    // A multi-city search repeats every leg's fares in `results`
    out.results = out.legs.flatMap((leg) => (isObj(leg) && Array.isArray(leg.results) ? leg.results : []))
  }
  return out
}

/**
 * One results section as the default view shows it, with what was left out:
 * `{ data, hidden, over, allOver }`. A multi-city flight search is split leg
 * by leg (each leg keeps its cheapest fares when none fits).
 */
export function sectionWithinBudget(section, data, search, opts = {}) {
  const kind = BUDGET_KINDS[section]
  const none = { data, hidden: 0, over: 0, allOver: false }
  if (!kind || budgetOf(search) === null || !isObj(data) || data.error) return none
  let hidden = 0
  let over = 0
  let lists = 0
  let listsAllOver = 0
  const legs = section === 'flights' && Array.isArray(data.legs) && data.legs.length > 0
  const split = (items) => {
    const s = splitByBudget(kind, items, search, opts)
    hidden += s.hidden
    over += s.over
    if (items.length) {
      lists += 1
      if (s.allOver) listsAllOver += 1
    }
    return s.shown
  }
  let out
  if (legs) out = mapLists(section, { ...data, results: undefined }, split)
  else out = mapLists(section, data, split)
  if (!over) return none
  return { data: out, hidden, over, allOver: lists > 0 && listsAllOver === lists }
}

/**
 * The results a helper that PICKS for the traveller should read (the
 * best-value package): nothing that alone costs more than the whole budget.
 * `keepWhenAllOver` (the Budget planner) leaves a list whose every item is
 * over as it is, so its counts still say "0 of 12 fit".
 */
export function resultsWithinBudget(results, search, { keepWhenAllOver = false } = {}) {
  if (!isObj(results) || budgetOf(search) === null) return results
  let out = results
  for (const [section, kind] of Object.entries(BUDGET_KINDS)) {
    const data = results[section]
    if (!isObj(data) || data.error) continue
    const strip = (items) => {
      const kept = items.filter((item) => budgetFitOf(kind, item, search)?.fit !== 'over')
      return keepWhenAllOver && !kept.length ? items : kept
    }
    const next = mapLists(section, data, strip)
    const same = (a, b) => (a?.length ?? -1) === (b?.length ?? -1)
    const changed = !same(next.results, data.results) || (next.legs || []).some((leg, i) => !same(leg?.results, data.legs?.[i]?.results))
    if (changed) {
      if (out === results) out = { ...results }
      out[section] = next
    }
  }
  return out
}
