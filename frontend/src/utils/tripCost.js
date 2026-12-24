// The money ledger of a plan: what My Plan costs for the whole party.
//
// A mirror of the "plan" half of backend/app/services/trip_cost.py, checked
// against the same hand-worked cases (backend/tests/fixtures/trip_cost/
// cases.json). The units, fixed once for the whole app:
//   - the budget is for the whole party and the whole trip;
//   - a live fare (live_fare === true) is already the total for everyone;
//   - an AI-written fare and an activity price are per person;
//   - a hotel rate is per room and night; rooms default to one per two
//     travellers (defaultRooms, the one room rule of the app).
// A price we do not have is unknown and is listed; it is never counted as 0.
// Amounts are whole cents inside, dollars outside.

const MAX_PRICE = 1_000_000_000
const SUM_TOLERANCE_CENTS = 100
const BASES = ['agent', 'estimate', 'factor', 'published', 'observed'] // weakest first
const KNOWN_KEYS = new Set(['flight', 'flights', 'hotel', 'activities', 'sim', 'itinerary_slots'])
const PLAIN_DECIMAL = /^\d+(\.\d+)?$/

const isInt = (v) => typeof v === 'number' && Number.isInteger(v)
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)
const dicts = (v) => (Array.isArray(v) ? v.filter(isObj) : [])
const text = (v) => (typeof v === 'string' ? v.trim() : '')
// Travellers or rooms beyond this are not a real party (the backend's MAX_COUNT)
const MAX_COUNT = 1000
const isCount = (v) => isInt(v) && v >= 1 && v <= MAX_COUNT
const weaker = (a, b) => (BASES.indexOf(a) <= BASES.indexOf(b) ? a : b)

/** The one room rule of the app: one room per two travellers, rounded up. */
export function defaultRooms(travellers) {
  const n = isCount(travellers) ? travellers : 1
  return Math.max(1, Math.ceil(n / 2))
}

// A finite number from 0 to MAX_PRICE, else null. A plain decimal written as
// text ("45") counts; any other text ("varies", "$45") does not.
function number(v) {
  if (typeof v === 'string' && PLAIN_DECIMAL.test(v.trim())) v = Number(v.trim())
  if (typeof v !== 'number' || !Number.isFinite(v)) return null
  return v >= 0 && v <= MAX_PRICE ? v : null
}
const positive = (v) => {
  const n = number(v)
  return n !== null && n > 0 ? n : null
}

// Dollars to cents, rounding half up on the number as written (19.995 is
// 20.00; binary floating point would say 19.99).
export function toCents(v) {
  const s = String(v)
  if (!PLAIN_DECIMAL.test(s)) return Math.round(v * 100)
  const [whole, frac = ''] = s.split('.')
  const padded = `${frac}000`
  return Number(whole) * 100 + Number(padded.slice(0, 2)) + (Number(padded[2]) >= 5 ? 1 : 0)
}
const usd = (cents) => cents / 100

function isoDay(v) {
  // ASCII digits only, and no year 0 (the backend's calendar starts at year 1)
  if (typeof v !== 'string' || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(v) || v.startsWith('0000')) return null
  const t = Date.parse(`${v}T00:00:00Z`)
  if (!Number.isFinite(t)) return null
  // Reject dates the calendar does not have (2027-02-31)
  return new Date(t).toISOString().slice(0, 10) === v ? t : null
}

/** Whole nights from departure to return (at least 1), or null without usable dates. */
export function tripNights(search) {
  const dep = isoDay(search?.departure_date)
  const ret = isoDay(search?.return_date)
  if (dep === null || ret === null || ret < dep) return null
  return Math.max(1, Math.round((ret - dep) / 86400000))
}

/** The party: { travellers, assumed } — one traveller, as an assumption, when none is given. */
export function partySize(search) {
  const n = search?.num_travelers
  return isCount(n) ? { travellers: n, assumed: false } : { travellers: 1, assumed: true }
}

/** True when a fare's price is already the total for all travellers. */
export const isPartyFare = (fare) => fare?.live_fare === true

/**
 * A fare's price for the whole party in dollars, or null when it has no
 * price. For lists and filters that only need the amount.
 */
export function fareForParty(fare, travellers) {
  const price = positive(fare?.price_usd)
  if (price === null) return null
  const n = isCount(travellers) ? travellers : 1
  return usd(isPartyFare(fare) ? toCents(price) : toCents(price) * n)
}

/** A hotel's cost for the stay and the party's rooms in dollars, or null. */
export function stayForParty(hotel, nights, rooms) {
  const nightly = positive(hotel?.price_per_night_usd)
  if (nightly !== null && nights !== null) return usd(toCents(nightly) * nights * rooms)
  const stated = positive(hotel?.total_price_usd)
  return stated !== null ? usd(toCents(stated) * rooms) : null
}

export function computeTripCost(req) {
  const search = isObj(req?.search) ? req.search : {}
  const sel = isObj(req?.selections) ? req.selections : null
  const lines = []
  const unknown = []
  const notes = []
  const assumptions = []
  const quantities = [] // { lo, hi, basis } in cents, or null
  let notIncluded = []

  const assume = (code, params = {}) => {
    if (!assumptions.some((a) => a.code === code)) assumptions.push({ code, params })
  }
  const line = (kind, label, cents, basis, params = {}) => {
    quantities.push({ lo: cents, hi: cents, basis })
    lines.push({ kind, label, lo: usd(cents), hi: usd(cents), basis, params })
  }
  const miss = (kind, label, reason) => {
    quantities.push(null)
    unknown.push({ kind, label, reason })
  }

  const party = partySize(search)
  const n = party.travellers
  if (party.assumed) assume('travellers_default')
  const young = ['children', 'infants'].some((k) => isInt(search[k]) && search[k] >= 1)
  const nights = tripNights(search)
  const multiCity = Array.isArray(search.destinations) && search.destinations.length >= 2
  const roomsGiven = isCount(req?.rooms)
  const rooms = roomsGiven ? req.rooms : defaultRooms(n)
  const faresFresh = req?.fares_fresh === true

  const flight = (f) => {
    const out = isObj(f.outbound) ? f.outbound : {}
    const [a, b] = [text(out.origin), text(out.destination)]
    const label = a && b ? `Flight ${a}–${b}` : 'Flight'
    const price = positive(f.price_usd)
    if (price === null) return miss('flight', label, 'no_price')
    if (isPartyFare(f)) {
      let basis = 'observed'
      if (!faresFresh || young) {
        basis = 'published'
        if (young) assume('live_fare_all_adults')
      }
      return line('flight', label, toCents(price), basis, { party_total: price, travellers: n })
    }
    if (young) assume('children_full_price')
    return line('flight', label, toCents(price) * n, 'agent', { per_person: price, travellers: n })
  }

  const hotel = (h) => {
    const label = text(h.name) || 'Hotel'
    if (multiCity) return miss('hotel', label, 'multi_city')
    const nightly = positive(h.price_per_night_usd)
    const stated = positive(h.total_price_usd)
    if (nightly !== null && nights !== null) {
      const recomputed = toCents(nightly) * nights
      if (stated !== null && Math.abs(toCents(stated) - recomputed) > SUM_TOLERANCE_CENTS) {
        notes.push({ code: 'sum_mismatch', params: { what: 'hotel_total', stated: usd(toCents(stated)), recomputed: usd(recomputed) } })
      }
      if (!roomsGiven) assume('rooms_default', { rooms })
      return line('hotel', label, recomputed * rooms, 'agent', { nightly, nights, rooms })
    }
    if (stated !== null) {
      if (!roomsGiven) assume('rooms_default', { rooms })
      return line('hotel', label, toCents(stated) * rooms, 'agent', { stay: stated, rooms })
    }
    return miss('hotel', label, nightly !== null ? 'no_dates' : 'no_price')
  }

  const activity = (a) => {
    const label = text(a.name) || 'Activity'
    const price = number(a.price_usd)
    if (price === null) return miss('activity', label, 'no_price')
    if (young) assume('children_full_price')
    return line('activity', label, toCents(price) * n, 'agent', { each: price, travellers: n })
  }

  const sim = (s) => {
    const label = text(s.plan_name) || text(s.name) || 'SIM'
    const price = positive(s.price_usd)
    if (price === null) return miss('sim', label, 'no_price')
    return line('sim', label, toCents(price), 'agent')
  }

  if (sel) {
    if (isObj(sel.flight)) flight(sel.flight)
    dicts(sel.flights).forEach(flight)
    if (isObj(sel.hotel)) hotel(sel.hotel)
    dicts(sel.activities).forEach(activity)
    if (isObj(sel.sim)) sim(sel.sim)
    notIncluded = ['meals', 'local_transport']
    for (const [key, value] of Object.entries(sel)) {
      if (KNOWN_KEYS.has(key)) continue
      if (dicts(value).some((x) => number(x.price_usd) !== null || number(x.estimated_cost_usd) !== null)) {
        notIncluded.push(key)
      }
    }
  }

  const known = quantities.filter(Boolean)
  const unknownCount = quantities.length - known.length
  const total = known.length
    ? known.reduce((t, q) => ({ lo: t.lo + q.lo, hi: t.hi + q.hi, basis: weaker(t.basis, q.basis) }))
    : null
  const sureLo = known.filter((q) => q.basis === 'observed').reduce((t, q) => t + q.lo, 0)

  let budget = null
  const limit = positive(search.budget_usd)
  if (limit !== null) {
    const covers = req?.budget_covers === 'person' ? 'person' : 'party'
    if (req?.budget_covers === null || req?.budget_covers === undefined) assume('budget_covers_default')
    const limitCents = toCents(limit) * (covers === 'person' ? n : 1)
    // A budget that rounds to no cents is no budget
    if (limitCents > 0) {
      let verdict
      if (sureLo > limitCents) verdict = 'over'
      else if (total && total.lo > limitCents) verdict = 'may_be_over'
      else if (unknownCount > 0 || !total) verdict = 'cannot_tell'
      else if (total.hi <= limitCents) verdict = 'within'
      else verdict = 'depends'
      const weak = !total || BASES.indexOf(total.basis) < BASES.indexOf('published')
      budget = { limit: usd(limitCents), covers, verdict, by_estimates: weak && verdict !== 'over' }
    }
  }

  return {
    total: total ? { lo: usd(total.lo), hi: usd(total.hi), unit: 'USD/trip', basis: total.basis } : null,
    sure_lo: usd(sureLo),
    lines,
    unknown,
    notes,
    assumptions,
    not_included: notIncluded,
    party: { travellers: n, nights, rooms },
    budget,
  }
}

/** The ledger of a plan as the drawer needs it: selections + the search they belong to. */
export function planLedger(selections, searchData) {
  return computeTripCost({
    search: searchData || {},
    selections: selections || {},
    budget_covers: 'party',
    // My Plan does not know when a fare was read, so a live fare counts as a
    // published price: it can show "may be over", never a sure "over".
    fares_fresh: false,
  })
}

/**
 * A price per person (an activity, an admission, a ticket) for the whole
 * party in dollars, or null when it is no usable price. Free (0) is a price.
 */
export function perPersonForParty(price, travellers) {
  const each = number(price)
  if (each === null) return null
  const n = isCount(travellers) ? travellers : 1
  return usd(toCents(each) * n)
}

/** A positive amount of money (a plain decimal written as text counts), else null. */
export const positiveAmount = (v) => positive(v)
