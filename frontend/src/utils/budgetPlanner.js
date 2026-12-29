// Budget planner: splits the trip budget into Flights / Stay / Activities /
// Everything else and checks the already-loaded results against each share.
// The budget and every share are for the WHOLE PARTY, and so is every price
// compared with them (utils/tripCost.js, the money ledger): a live fare as
// read, an AI-written fare and an activity price × travellers, a hotel rate
// × nights × rooms. Agent prices are LLM output, so any non-finite or
// non-positive price is "unknown": never fits, never "over".

import { defaultRooms, fareForParty, isPartyFare, partySize, stayForParty, tripNights as ledgerNights } from './tripCost'

export const PLANNER_KEYS = ['flights', 'stay', 'activities']
const ACTIVITY_SHARE = 0.15
const STEP = 10 // slider step; defaults sit on this grid
// Prices are fractional and summed/scaled, so compare with a little slack
const EPSILON = 1e-9
const fitsWithin = (amount, share) => amount <= share + EPSILON
const ceilStep = (n) => Math.ceil((n - EPSILON) / STEP) * STEP
const floorStep = (n) => Math.floor((n + EPSILON) / STEP) * STEP
const roundStep = (n) => Math.round(n / STEP) * STEP

const num = (v) => {
  if (typeof v !== 'number' && !(typeof v === 'string' && v.trim() !== '')) return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}
const positive = (v) => {
  const n = num(v)
  return n !== null && n > 0 ? n : null
}

const listOf = (section) =>
  section && !section.error && Array.isArray(section.results) ? section.results.filter(Boolean) : []

const median = (nums) => {
  const v = nums.slice().sort((x, y) => x - y)
  const mid = Math.floor(v.length / 2)
  return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2
}

/** Whole nights of the trip, or null without usable dates (seven nights are never assumed). */
export function tripNights(searchData) {
  return ledgerNights(searchData)
}

// The party a search is for: travellers, nights and rooms (one per two).
function partyOf(searchData) {
  const travellers = partySize(searchData).travellers
  return { travellers, nights: ledgerNights(searchData), rooms: defaultRooms(travellers) }
}

// Same fields as planHelpers.sameFlight, as a Set-friendly string
export function flightKey(f) {
  return [f?.leg_index ?? '', f?.price_usd, f?.outbound?.airline ?? f?.airline, f?.outbound?.flight_number ?? f?.flight_number].join('|')
}

// Flight legs to check: [{ fares }]; a one-way/round-trip search is one leg
function flightLegs(section) {
  if (!section || section.error) return []
  if (section.legs?.length > 0) {
    return section.legs.map((leg) => ({ fares: (Array.isArray(leg?.results) ? leg.results : []).filter(Boolean) }))
  }
  return [{ fares: listOf(section) }]
}

// The cheapest fare of a leg for the whole party
const cheapestFare = (fares, travellers) => {
  const prices = fares.map((f) => fareForParty(f, travellers)).filter((p) => p !== null)
  return prices.length ? Math.min(...prices) : null
}

// Keep the three categories, put the rest in `other`; if they overshoot the
// total, scale them down proportionally (floored) so other stays ≥ 0.
function fitToTotal({ flights, stay, activities }, total) {
  const parts = { flights, stay, activities }
  const used = flights + stay + activities
  if (used > total) {
    const scale = total / used
    for (const k of PLANNER_KEYS) parts[k] = Math.floor(parts[k] * scale)
  }
  return { ...parts, other: total - (parts.flights + parts.stay + parts.activities) }
}

// Defaults that overshoot the total give way in order: activities (to 0),
// then stay (to 0); flights shrink only when the fare alone exceeds the total.
// Shrunk shares snap down to the $10 grid; `other` takes what is left.
function defaultsWithin({ flights, stay, activities }, total) {
  const f = Math.min(flights, total)
  const s = Math.min(stay, floorStep(total - f))
  const a = Math.min(activities, floorStep(total - f - s))
  return { flights: f, stay: s, activities: a, other: total - f - s - a }
}

export function defaultAllocation(searchData, results) {
  const budget = positive(searchData?.budget_usd)
  if (budget === null) return null
  const total = Math.round(budget)
  const r = results || {}

  const party = partyOf(searchData)
  const legCheapest = flightLegs(r.flights).map((leg) => cheapestFare(leg.fares, party.travellers)).filter((p) => p !== null)
  // Rounded up so the default shares cover the cheapest fare and the median hotel
  const flights = legCheapest.length ? ceilStep(legCheapest.reduce((t, p) => t + p, 0)) : 0

  const stays = listOf(r.hotels).map((h) => stayForParty(h, party.nights, party.rooms)).filter((p) => p !== null)
  const stay = stays.length ? ceilStep(median(stays)) : 0

  return defaultsWithin({ flights, stay, activities: roundStep(total * ACTIVITY_SHARE) }, total)
}

const sumOf = (a) => a.flights + a.stay + a.activities + a.other

// Move one category; the difference comes from / goes to `other`, clamped so
// `other` never drops below 0. The total stays constant.
export function reallocate(allocation, key, value, total = sumOf(allocation)) {
  if (!PLANNER_KEYS.includes(key)) return allocation
  const rest = PLANNER_KEYS.filter((k) => k !== key).reduce((t, k) => t + allocation[k], 0)
  const v = Math.min(Math.max(0, Math.round(num(value) ?? 0)), Math.max(0, total - rest))
  return { ...allocation, [key]: v, other: total - rest - v }
}

// The user edited the total: `other` absorbs the change first
export function withTotal(allocation, total) {
  const t = Math.max(0, Math.round(num(total) ?? 0))
  return fitToTotal(allocation, t)
}

function fitFlights(section, share, travellers) {
  const fits = new Set()
  const over = new Set()
  const legs = flightLegs(section)
  const multi = !!section?.legs?.length
  const cheapest = legs.map((leg) => cheapestFare(leg.fares, travellers))
  const cheapestTotal = cheapest.reduce((t, p) => t + (p ?? 0), 0)
  // unknown: fares with no price, which are not judged at all.
  // estimated: judged fares whose price was written by AI (not a live fare).
  let unknown = 0
  let estimated = 0
  legs.forEach((leg, i) => {
    // A leg with no priced fare is unknown as a whole
    if (cheapest[i] === null) {
      unknown += leg.fares.length
      return
    }
    const cap = multi ? (share * cheapest[i]) / cheapestTotal : share
    for (const f of leg.fares) {
      const p = fareForParty(f, travellers)
      if (p === null) {
        unknown += 1
        continue
      }
      if (!isPartyFare(f)) estimated += 1
      ;(fitsWithin(p, cap) ? fits : over).add(flightKey(f))
    }
  })
  return { fits, over, count: fits.size, total: fits.size + over.size, unknown, estimated }
}

function fitHotels(section, share, party) {
  const fits = new Set()
  const over = new Set()
  let unknown = 0
  for (const h of listOf(section)) {
    const stay = stayForParty(h, party.nights, party.rooms)
    if (!h.name || stay === null) {
      unknown += 1
      continue
    }
    ;(fitsWithin(stay, share) ? fits : over).add(h.name)
  }
  // Every hotel rate is AI-written (the ledger's basis for a stay is "agent")
  return { fits, over, count: fits.size, total: fits.size + over.size, unknown, estimated: fits.size + over.size }
}

function pickActivities(section, share, travellers) {
  // An activity price is per person: the party pays it once for each traveller
  const forParty = (v) => {
    const p = num(v)
    return p === null ? null : p * travellers
  }
  const all = listOf(section)
  const priced = all
    .map((a, i) => ({ a, i, p: forParty(a.price_usd), s: num(a.similarity_score) }))
    .filter((x) => x.a.name && x.p !== null && x.p >= 0)
  priced.sort((x, y) => {
    if (x.s !== y.s) {
      if (x.s === null) return 1
      if (y.s === null) return -1
      return y.s - x.s
    }
    return x.p - y.p || x.i - y.i
  })
  const picked = new Set()
  // Priced activities that didn't make the budget cut — the "over" set lets the
  // UI dim or hide them when "Show only what fits" is on. Free and unknown-price
  // activities are never "over" (free always fit; unknown prices are not judged).
  const over = new Set()
  let spent = 0
  for (const { a, p } of priced) {
    if (p === 0) picked.add(a.name)
    else if (fitsWithin(spent + p, share)) {
      picked.add(a.name)
      spent += p
    } else {
      over.add(a.name)
    }
  }
  // Every activity price is AI-written and per person
  return { picked, over, spent: Math.round(spent * 100) / 100, unknown: all.length - priced.length, estimated: priced.length }
}

export function fitResults(results, allocation, searchData) {
  const r = results || {}
  const party = partyOf(searchData)
  return {
    hotels: fitHotels(r.hotels, allocation.stay, party),
    flights: fitFlights(r.flights, allocation.flights, party.travellers),
    activities: pickActivities(r.activities, allocation.activities, party.travellers),
    nights: party.nights,
    rooms: party.rooms,
    travellers: party.travellers,
  }
}

/**
 * What the planner's "fits" rests on, for the sentence under it:
 * { unknown, estimated, judged } — options with no price (never judged),
 * judged options whose price was written by AI, and all judged options.
 */
export function fitBasis(fit) {
  const parts = [fit?.flights, fit?.hotels, fit?.activities].filter(Boolean)
  const sum = (key) => parts.reduce((t, p) => t + (Number.isInteger(p[key]) ? p[key] : 0), 0)
  const judged = (fit?.flights?.total || 0) + (fit?.hotels?.total || 0) + (fit?.activities?.picked?.size || 0) + (fit?.activities?.over?.size || 0)
  return { unknown: sum('unknown'), estimated: sum('estimated'), judged }
}

// Predicates for buildBestValuePackage's { caps } option
export function capsFromFit(fit) {
  return {
    hotel: (h) => fit.hotels.fits.has(h?.name),
    flight: (f) => fit.flights.fits.has(flightKey(f)),
  }
}
