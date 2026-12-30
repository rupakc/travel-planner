// Shared transport-mode helpers (mirror of the backend predicate in
// schemas/request.py). A ground-only selection (no "flight") skips the flights
// agent server-side, so the client must not expect a flights section.

/**
 * Whether a search runs the flights agent.
 * True for today's default (modes unset/empty) and any set including "flight";
 * false only for a non-empty ground-only array.
 * @param {string[]|null|undefined} transportModes
 * @returns {boolean}
 */
export function wantsFlights(transportModes) {
  if (!Array.isArray(transportModes) || transportModes.length === 0) return true
  return transportModes.includes('flight')
}
