// Trip options shared by the Search form, Compare, recent searches and
// Preferences: the flight trip type (round trip / one way) and the
// "Carbon footprint" appetite dial (TravelSearchRequest `trip_type` and
// `carbon_appetite`). Pure helpers; every value is normalised so a missing,
// legacy or malformed value falls back to today's behaviour.

export const TRIP_TYPES = Object.freeze(['round_trip', 'one_way'])
export const DEFAULT_TRIP_TYPE = 'round_trip'
export const DEFAULT_CARBON_APPETITE = 0.5

/**
 * A known trip type, else `fallback` (round trip by default).
 * @param {unknown} value
 * @param {string} [fallback]
 */
export function normalizeTripType(value, fallback = DEFAULT_TRIP_TYPE) {
  return TRIP_TYPES.includes(value) ? value : fallback
}

/**
 * The trip type a saved search should reopen with. A search saved before
 * the trip type existed had no field: an empty return date then meant
 * "no return flight", so it reopens as one way; otherwise round trip.
 * @param {{trip_type?: unknown, return_date?: unknown}} search
 */
export function tripTypeForSearch(search) {
  if (TRIP_TYPES.includes(search?.trip_type)) return search.trip_type
  return search?.return_date ? 'round_trip' : 'one_way'
}

/**
 * A finite number clamped to 0..1, else the balanced default. Numeric
 * strings (e.g. from a range input or older storage) are accepted.
 * @param {unknown} value
 */
export function normalizeCarbonAppetite(value) {
  if (value === null || value === undefined || value === '') return DEFAULT_CARBON_APPETITE
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return DEFAULT_CARBON_APPETITE
  return Math.min(1, Math.max(0, n))
}

/**
 * The band the backend uses (C1): < 0.34 low, < 0.67 balanced, else flexible.
 * @param {unknown} value
 * @returns {'low'|'balanced'|'flexible'}
 */
export function carbonBand(value) {
  const n = normalizeCarbonAppetite(value)
  if (n < 0.34) return 'low'
  if (n < 0.67) return 'balanced'
  return 'flexible'
}

/**
 * The trip-option fields of a search request, normalised.
 * @param {{trip_type?: unknown, carbon_appetite?: unknown}} form
 */
export function tripOptionsPayload(form) {
  return {
    trip_type: normalizeTripType(form?.trip_type),
    carbon_appetite: normalizeCarbonAppetite(form?.carbon_appetite),
  }
}
