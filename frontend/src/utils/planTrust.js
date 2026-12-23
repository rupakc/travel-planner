// Trust/verification tally for a My Plan. Pure, defensive: every bucket may be
// undefined/null/not-an-array, items may be null or missing fields, and the
// per-item `verification` may be absent or malformed. Never throws.
//
// Signals come from the same evidence the backend attaches to each section:
//   item.verification.status    'verified' | 'partial' | 'unverified' | 'conflict'
//   item.verification.authority 'official' (an official fact backs the item)
//   item.live_fare === true     flights only — a live SerpAPI fare, not an estimate
//   item.link_verified === true hotels/activities/places — the listing was found online
//
// Hotel/activity prices in this app are always AI estimates; flight prices are
// estimates unless a live fare was found; places/events show no price.

const isObj = (v) => !!v && typeof v === 'object'

// Only verifiable items in the five buckets count toward trust. Other buckets
// (sim, tips, getting_around, …) are ignored.
const asItems = (v) => (Array.isArray(v) ? v.filter(isObj) : [])

function verification(item) {
  const v = isObj(item) ? item.verification : null
  return isObj(v) ? v : null
}

const isVerified = (item) => verification(item)?.status === 'verified'
const isOfficial = (item) => verification(item)?.authority === 'official'
const isLinkVerified = (item) => isObj(item) && item.link_verified === true
const hasLiveFare = (item) => isObj(item) && item.live_fare === true

// An official fact backs a whole section (visa / emergency card / forex).
function sectionIsOfficial(sections, key) {
  const sec = isObj(sections) ? sections[key] : null
  return verification(sec)?.authority === 'official'
}

/**
 * Tally the verification/trust signals across a plan's selectable items.
 * @param {object|null} selections My Plan selections.
 * @param {object|null} sections   Section payloads keyed by name (visa, emergency_card, forex).
 * @returns {{total:number, confirmed:number, verified:number, official:number,
 *            live:number, foundOnline:number, estimatedPrices:number,
 *            officialFacts:{visa:boolean, emergency:boolean, forex:boolean}}}
 */
export function computePlanTrust(selections, sections = null) {
  const flights = asItems(selections?.flights)
  const hotel = isObj(selections?.hotel) ? selections.hotel : null
  const activities = asItems(selections?.activities)
  const places = asItems(selections?.places_to_see)
  const events = asItems(selections?.events)

  // kind drives the flight-only (live_fare) and price-estimate rules.
  const items = [
    ...flights.map((item) => ({ item, kind: 'flight' })),
    ...(hotel ? [{ item: hotel, kind: 'hotel' }] : []),
    ...activities.map((item) => ({ item, kind: 'activity' })),
    ...places.map((item) => ({ item, kind: 'place' })),
    ...events.map((item) => ({ item, kind: 'event' })),
  ]

  let total = 0
  let confirmed = 0
  let verified = 0
  let official = 0
  let live = 0
  let foundOnline = 0
  let estimatedPrices = 0

  for (const { item, kind } of items) {
    total += 1

    const ver = isVerified(item)
    const link = isLinkVerified(item)
    const fare = kind === 'flight' && hasLiveFare(item)

    if (ver) verified += 1
    if (isOfficial(item)) official += 1
    if (fare) live += 1
    if (link && !ver) foundOnline += 1
    if (ver || fare || link) confirmed += 1

    if (kind === 'flight') {
      if (!fare) estimatedPrices += 1
    } else if (kind === 'hotel' || kind === 'activity') {
      estimatedPrices += 1
    }
  }

  return {
    total,
    confirmed,
    verified,
    official,
    live,
    foundOnline,
    estimatedPrices,
    officialFacts: {
      visa: sectionIsOfficial(sections, 'visa'),
      emergency: sectionIsOfficial(sections, 'emergency_card'),
      forex: sectionIsOfficial(sections, 'forex'),
    },
  }
}
