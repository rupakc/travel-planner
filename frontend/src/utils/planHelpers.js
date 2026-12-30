import i18n from '../i18n'
import { fmtNumber } from '../i18n/format'
import { cachedOrSame } from './cityNames'
import { cityName, planLedger } from './tripCost'

const usd0 = (n) => fmtNumber(Math.round(n), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

const THEMES = {
  food: ['Foodie', 'Culinary', 'Gourmet', 'Tasty'],
  history: ['Historic', 'Ancient', 'Timeless', 'Heritage'],
  adventure: ['Wild', 'Epic', 'Daring', 'Thrilling'],
  culture: ['Cultural', 'Artistic', 'Vibrant', 'Soulful'],
  nature: ['Green', 'Natural', 'Serene', 'Wilderness'],
  shopping: ['Shopaholic', 'Boutique', 'Bazaar', 'Market'],
  nightlife: ['Midnight', 'Neon', 'After-Dark', 'Starlit'],
  wellness: ['Zen', 'Blissful', 'Peaceful', 'Tranquil'],
  art: ['Artsy', 'Creative', 'Gallery', 'Canvas'],
  family: ['Family', 'Joyful', 'Sunny', 'Playful'],
}

const TRIP_NOUNS = [
  'Adventure', 'Escape', 'Journey', 'Odyssey', 'Expedition',
  'Quest', 'Voyage', 'Getaway', 'Trail', 'Safari',
]

const SEASONAL = {
  spring: ['Blossom', 'Fresh', 'Springtime'],
  summer: ['Sunny', 'Sizzling', 'Tropical'],
  fall: ['Golden', 'Autumn', 'Amber'],
  winter: ['Frosty', 'Cozy', 'Snowbound'],
}

function getSeason(dateStr) {
  if (!dateStr) return null
  const month = new Date(dateStr).getMonth() + 1
  if (month >= 3 && month <= 5) return 'spring'
  if (month >= 6 && month <= 8) return 'summer'
  if (month >= 9 && month <= 11) return 'fall'
  return 'winter'
}

const pick = (arr) => arr[Math.floor(Math.random() * arr.length)]

export function generatePlanName(destination, interests = [], departureDate = null) {
  let adj
  const interest = interests?.[0]
  if (interest && THEMES[interest]) {
    adj = pick(THEMES[interest])
  } else {
    const season = getSeason(departureDate)
    adj = season ? pick(SEASONAL[season]) : pick(['Grand', 'Dreamy', 'Cosmic', 'Wanderlust'])
  }
  const noun = pick(TRIP_NOUNS)
  const dest = destination || 'Mystery'
  return `The ${adj} ${dest} ${noun}`
}

// ── Plan cost ────────────────────────────────────────────────────────────
// One arithmetic for every screen that shows what a plan costs: the money
// ledger (utils/tripCost.js, the mirror of backend services/trip_cost.py).
// Everything is for the whole party: a live fare as read, an AI-written
// fare and an activity price × travellers, a hotel rate × nights × rooms.
// A price we do not have is listed as unknown, never counted as 0.

const PART_OF = { flight: 'flights', hotel: 'hotel', activity: 'activities', sim: 'sim', transport: 'transport' }
const PART_LABEL = { flights: 'Flights', hotel: 'Hotel', activities: 'Activities', sim: 'SIM / eSIM', transport: 'Transport' }

/**
 * Everything the cost views need, from one ledger:
 * { parts: [{key, label, amount, lines}], total, perPerson, unknown,
 *   byEstimates, party: {travellers, nights, rooms}, assumptions, budget,
 *   ledger }.
 * `parts` are the priced categories, biggest first. `byEstimates` is true
 * when any counted price is AI-written (not a live fare).
 */
export function planCostDetail(selections, searchData = null) {
  const ledger = planLedger(selections, searchData)
  const byKey = new Map()
  for (const ln of ledger.lines) {
    const key = PART_OF[ln.kind]
    if (!key) continue
    const part = byKey.get(key) || { key, label: PART_LABEL[key], amount: 0, lines: [] }
    part.amount = Math.round((part.amount + ln.lo) * 100) / 100
    part.lines.push(ln)
    byKey.set(key, part)
  }
  const parts = [...byKey.values()].filter((p) => p.amount > 0).sort((a, b) => b.amount - a.amount)
  const total = ledger.total ? ledger.total.lo : 0
  const n = ledger.party.travellers
  return {
    parts,
    total,
    perPerson: n > 1 && total > 0 ? total / n : null,
    unknown: ledger.unknown,
    byEstimates: !!ledger.total && ledger.total.basis === 'agent',
    // every counted price is AI-written (false: a live fare is among them)
    allEstimates: ledger.lines.length > 0 && ledger.lines.every((l) => l.basis === 'agent'),
    party: ledger.party,
    assumptions: ledger.assumptions.map((a) => a.code),
    budget: ledger.budget,
    ledger,
  }
}

/**
 * How one cost category was counted, as a short phrase ("price per person
 * × 3"), or null when there is nothing to add. One wording for every screen
 * that lists a plan's parts (the cost breakdown, the trip watch preview).
 * `part` is one of planCostDetail's `parts`, `party` its `party`, `t` the
 * plan namespace's. On a multi-city trip the hotel says which city's nights
 * it is for (`name` turns an airport code into its city, as in unknownNames).
 */
export function costHow(part, party, t, name = null) {
  if (part.key === 'flights') {
    const live = part.lines.filter((l) => l.params?.party_total !== undefined).length
    if (live === part.lines.length) return t('cost.how.flightParty')
    if (live === 0) return party.travellers > 1 ? t('cost.how.perPerson', { n: party.travellers }) : null
    return t('cost.how.flightMixed')
  }
  if (part.key === 'hotel' && part.lines.length > 0 && part.lines.every((l) => l.params?.nightly !== undefined)) {
    // The nights the line was priced for: its own city's on a multi-city trip
    const { nights, city, stop, visit } = part.lines[0].params
    const where = city === undefined ? '' : stopName(city, name)
    if (!where) return t('cost.how.hotel', { nights, rooms: party.rooms })
    // a city the trip comes to twice: say which stop this stay is
    return visit !== undefined
      ? t('cost.how.hotelCityStop', { city: where, stop: stop + 1, nights, rooms: party.rooms })
      : t('cost.how.hotelCity', { city: where, nights, rooms: party.rooms })
  }
  if (part.key === 'activities' && party.travellers > 1) return t('cost.how.perPerson', { n: party.travellers })
  return null
}

const UNKNOWN_CAT = { flight: 'flights', hotel: 'hotel', activity: 'activities', sim: 'sim' }
const FALLBACK_LABELS = new Set(['Hotel', 'Activity', 'SIM', 'Flight'])

/**
 * Names for the items that have no price, in the reader's language: the
 * item's own name, else its category ("Flights"); each name once. A city of
 * a multi-city trip with no hotel picked reads "stay in Rome (no hotel
 * picked)", and when the trip comes to that city more than once it says
 * which stop of the trip. `t` is the plan namespace's; `name` turns an
 * airport code into its city (from useAirportCities; by default the cities
 * already looked up in this session, so a printed plan names them too).
 */
export function unknownNames(unknown, t, name = null) {
  const names = (unknown || []).map((u) => {
    if (u.kind === 'hotel' && u.reason === 'no_hotel') {
      const city = stopName(u.city, name)
      if (!city) return t('cost.stayNoHotel')
      return u.visit !== undefined && Number.isInteger(u.stop)
        ? t('cost.stayInStop', { city, stop: u.stop + 1 })
        : t('cost.stayIn', { city })
    }
    return u.kind === 'flight' || !u.label || FALLBACK_LABELS.has(u.label)
      ? t(`cost.cat.${UNKNOWN_CAT[u.kind]}`, { defaultValue: u.label || '' })
      : u.label
  })
  return [...new Set(names.filter(Boolean))]
}

/** A stop of the trip as people say it ("Rome"), an airport code named by `name` when it can. */
export function stopName(city, name = null) {
  return cityName((name && name(city)) || cachedOrSame(city))
}

/**
 * The hotels left out because nobody can say which city of a multi-city
 * trip they are in (so there are no nights to price them for), by name.
 */
export function unplacedHotels(unknown, t) {
  return (unknown || [])
    .filter((u) => u.kind === 'hotel' && (u.reason === 'no_city' || u.reason === 'city_not_in_trip'))
    .map((u) => (!u.label || FALLBACK_LABELS.has(u.label) ? t('cost.cat.hotel') : u.label))
}

// Per-category split of the plan's cost, biggest first. Only categories with
// a known price are included — local transport has free-text fares only.
export function computePlanCostBreakdown(selections, searchData = null) {
  return planCostDetail(selections, searchData).parts.map(({ key, label, amount }) => ({ key, label, amount }))
}

export function computePlanCost(selections, searchData = null) {
  return planCostDetail(selections, searchData).total
}

/**
 * How a plan stands against the budget, for the whole party:
 * { status: 'under' | 'over' | 'unknown', amount, label } or null (no
 * budget, or nothing priced and nothing unknown). 'unknown' means an item
 * has no price, so "under budget" cannot be claimed; a plan already above
 * the budget is 'over' whatever is missing.
 */
export function planBudgetStatus(selections, searchData = null) {
  const d = planCostDetail(selections, searchData)
  if (!d.budget || (d.total <= 0 && !d.unknown.length)) return null
  const { verdict, limit, by_estimates: est } = d.budget
  const diff = Math.abs(limit - d.total)
  const amount = Math.round(diff)
  if (verdict === 'over' || verdict === 'may_be_over') {
    return { status: 'over', amount, label: i18n.t(est ? 'plan:util.budgetOverEst' : 'plan:util.budgetOver', { amount: usd0(diff) }) }
  }
  if (verdict === 'cannot_tell') {
    return { status: 'unknown', amount, label: i18n.t('plan:util.budgetUnknown', { count: d.unknown.length }) }
  }
  return { status: 'under', amount, label: i18n.t(est ? 'plan:util.budgetUnderEst' : 'plan:util.budgetUnder', { amount: usd0(diff) }) }
}

/** Tailwind classes for a budget status on a light or a dark surface. */
export function budgetTone(status, dark = false) {
  if (status === 'under') return dark ? 'bg-green-500/20 text-green-200' : 'bg-green-100 text-green-700'
  if (status === 'over') return dark ? 'bg-red-500/20 text-red-200' : 'bg-red-100 text-red-700'
  // "Cannot tell" is a plain sentence, never a coloured pill
  return dark ? 'text-white' : 'text-gray-700'
}

// A bare total against a budget, when there is no plan to read (kept for
// callers that only have two numbers). Prefer planBudgetStatus.
export function getBudgetStatus(cost, budgetUsd) {
  if (!budgetUsd || cost <= 0) return null
  const diff = budgetUsd - cost
  if (diff >= 0) {
    return { status: 'under', amount: Math.round(diff), label: i18n.t('plan:util.budgetUnder', { amount: usd0(diff) }) }
  }
  return { status: 'over', amount: Math.round(Math.abs(diff)), label: i18n.t('plan:util.budgetOver', { amount: usd0(Math.abs(diff)) }) }
}

// Identity check for per-leg flight selections (multi-city trips)
export function sameFlight(a, b) {
  if (!a || !b) return false
  return (
    (a.leg_index ?? null) === (b.leg_index ?? null) &&
    a.price_usd === b.price_usd &&
    (a.outbound?.airline ?? a.airline) === (b.outbound?.airline ?? b.airline) &&
    (a.outbound?.flight_number ?? a.flight_number) === (b.outbound?.flight_number ?? b.flight_number)
  )
}

export function countSelections(selections) {
  return (
    (selections?.flight ? 1 : 0) +
    (selections?.flights?.length || 0) +
    (selections?.hotel ? 1 : 0) +
    (selections?.activities?.length || 0) +
    (selections?.places_to_see?.length || 0) +
    (selections?.gastronomy?.length || 0) +
    (selections?.walking_tours?.length || 0) +
    (selections?.sim ? 1 : 0) +
    (selections?.getting_around?.length || 0) +
    (selections?.transport?.length || 0) +
    (selections?.insurance?.length || 0) +
    (selections?.tips?.length || 0) +
    (selections?.place_facts?.length || 0) +
    (selections?.events?.length || 0) +
    (selections?.layovers?.length || 0) +
    (selections?.itinerary_slots?.length || 0) +
    (selections?.packing_list ? 1 : 0)
  )
}

// Cross-platform dedupe key for a stored layover selection. Must match the
// Android client exactly: `airport_code + "|" + leg_key`, where leg_key is
// `"<dir>|<origin>-<destination>"` (dir "out"/"ret"). Same flight+layover ⇒
// same key on both platforms, so saved plans dedupe across devices.
export const layoverKey = (lo) => `${lo?.airport_code || ''}|${lo?.leg_key || ''}`

export const EMPTY_SELECTIONS = {
  flight: null,
  flights: [],
  hotel: null,
  activities: [],
  places_to_see: [],
  gastronomy: [],
  walking_tours: [],
  sim: null,
  tips: [],
  getting_around: [],
  events: [],
  insurance: [],
  transport: [],
  layovers: [],
  itinerary_notes: {},
  itinerary_edits: {},
  itinerary_slots: [],
  itinerary_layout: null,
  packing_list: null,
}

// Plan fields that hold a LIST of items (the rest hold a single item or null).
const PLAN_LIST_FIELDS = ['activities', 'tips', 'getting_around', 'itinerary_slots', 'places_to_see', 'gastronomy', 'events', 'walking_tours', 'place_facts', 'insurance', 'transport']
// The dedupe key per list field (so the same item is never added twice). A
// value may be a field name or a function for a composite key — insurance
// dedupes by provider+name, matching the section's `provider|name` key so two
// generically-named plans ("Basic") from different providers don't collide.
const PLAN_ID_KEY = { tips: 'title', itinerary_slots: 'key', walking_tours: 'url', place_facts: 'id', insurance: (it) => `${it?.provider || ''}|${it?.name || ''}`, transport: (it) => `${it?.from || ''}|${it?.to || ''}|${it?.mode || ''}` }
const idOf = (field, item) => {
  const k = PLAN_ID_KEY[field] || 'name'
  return typeof k === 'function' ? k(item) : (item || {})[k]
}

// Pure reducer for a backend `plan_action` event (`{action, field, data}`),
// shared by ChatPage, ResultsPage and the Trip Co-pilot drawer so a co-pilot
// "add to My Plan" mutates the exact same selections the My Plan view reads —
// the same effect as tapping Add in the UI. Returns a NEW selections object.
export function applyPlanAction(selections, { action, field, data } = {}) {
  const s = selections || EMPTY_SELECTIONS
  if (action === 'clear') {
    if (field === 'all') return { ...EMPTY_SELECTIONS }
    if (PLAN_LIST_FIELDS.includes(field)) return { ...s, [field]: [] }
    return { ...s, [field]: null }
  }
  if (action === 'set') return { ...s, [field]: data }
  if (action === 'add') {
    if (!PLAN_LIST_FIELDS.includes(field)) return { ...s, [field]: data }
    const arr = s[field] || []
    if (data && arr.some((item) => idOf(field, item) === idOf(field, data))) return s
    return { ...s, [field]: [...arr, data] }
  }
  if (action === 'remove') {
    if (!PLAN_LIST_FIELDS.includes(field)) return { ...s, [field]: null }
    return { ...s, [field]: (s[field] || []).filter((item) => idOf(field, item) !== idOf(field, data || {})) }
  }
  return s
}
