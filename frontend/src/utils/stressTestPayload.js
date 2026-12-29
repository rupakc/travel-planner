import { arrangeItinerary } from './itineraryLayout'
import { apiReturnDate } from './compare'
import { scheduleDays, scheduleOrder } from './schedule'

const RECHECK_FALLBACK = "Couldn't re-check — try again"

const withoutVerification = (section) => {
  if (!section || typeof section !== 'object') return null
  const { verification: _verification, ...rest } = section
  return rest
}

// Just what the budget check reads from a hotel: its prices and, on a
// multi-city trip, which city it is in (a stay is priced for its own city's
// nights), by name and by the stop the server wrote on it.
function hotelPrices(section) {
  if (!section || typeof section !== 'object' || section.error || !Array.isArray(section.results)) return null
  return {
    results: section.results
      .filter((h) => h && typeof h === 'object')
      .map(({ name, price_per_night_usd, total_price_usd, city, stop_index }) => ({
        name, price_per_night_usd, total_price_usd,
        ...(city !== undefined ? { city } : {}),
        ...(stop_index !== undefined ? { stop_index } : {}),
      })),
  }
}

/**
 * The itinerary as the user now sees it: arranged by their layout, with
 * removed activities left out, their edits (activity/location/cost) applied
 * and estimated start/end times and travel between stops added — what
 * ItinerarySection shows. Each day's slots are listed in the order they are
 * timed, so every `transit_from_prev` is from the slot listed just before.
 */
function editedItinerary(itinerary, selections) {
  const edits = selections?.itinerary_edits || {}
  const { removed: _removed, changed: _changed, verification: _verification, ...arranged } =
    arrangeItinerary(itinerary, selections?.itinerary_layout, edits)
  return {
    ...arranged,
    days: scheduleDays(arranged.days, edits).map((day) => ({
      ...day,
      slots: scheduleOrder(day).map((i) => day.slots[i]).map((slot) => {
        const edit = edits[slot.key] || {}
        // `key` is client-only layout bookkeeping
        const { notes, key: _key, ...rest } = slot
        return {
          ...rest,
          // the original description no longer matches an edited activity
          // (same test as the on-screen row: any falsy edit keeps it)
          ...(!edit.activity && notes !== undefined ? { notes } : {}),
          activity: edit.activity || slot.activity,
          location: edit.location ?? slot.location,
          estimated_cost_usd: edit.cost ?? slot.estimated_cost_usd,
        }
      }),
    })),
  }
}

/** POST /api/stress-test body for re-checking the edited itinerary. */
export function buildStressTestPayload(searchData, results, selections) {
  return {
    ...searchData,
    return_date: apiReturnDate(searchData?.return_date),
    itinerary: editedItinerary(results.itinerary, selections),
    flights: withoutVerification(results.flights),
    // So the server's budget check can price the stay (services/trip_cost.py)
    hotels: hotelPrices(results.hotels),
    visa: withoutVerification(results.visa),
    weather: withoutVerification(results.weather),
  }
}

/** Identifies the edited itinerary a re-check ran against (layout + edits). */
export function recheckFingerprint(itinerary, selections) {
  return JSON.stringify(editedItinerary(itinerary, selections).days)
}

/** The server's string `detail` (e.g. a 429 message), else a generic retry hint. */
export function recheckErrorMessage(err) {
  const detail = err?.response?.data?.detail
  return typeof detail === 'string' && detail.trim() ? detail : RECHECK_FALLBACK
}
