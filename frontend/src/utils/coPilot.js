// Shared Trip Co-pilot v2 client helpers (requirement 1 + capability negotiation).

// What this web client can render. Sent on every /api/chat call so the backend
// only offers tools / emits confirm steps to a client that can handle them
// (a new backend + an old SPA that omits this stays on today's behaviour).
export const COPILOT_CAPABILITIES = { tools: true, confirm: true, chips_v2: true }

// A compact echo of the search request that produced the current results, read
// by the backend context digest. Only plain, bounded fields; never the URL.
function searchCriteria(searchData) {
  if (!searchData || typeof searchData !== 'object') return null
  const dest = searchData.destination
  const dests = Array.isArray(searchData.destinations) ? searchData.destinations : null
  if (!dest && !(dests && dests.length)) return null
  return {
    origin: searchData.origin || null,
    destination: dest || null,
    destinations: dests,
    departure_date: searchData.departure_date || null,
    return_date: searchData.return_date || null,
    num_travelers: searchData.num_travelers || null,
    budget_usd: searchData.budget_usd ?? null,
    interests: Array.isArray(searchData.interests) ? searchData.interests : undefined,
    nationality: searchData.nationality || null,
    trip_type: searchData.trip_type || null,
    pace: searchData.pace || null,
  }
}

// Build the additive `page_context` object. `page` is the stable route id (never
// the URL); `activeSection`/`surface` say what the traveller is looking at.
export function buildPageContext({
  page, searchData, activeSection, surface, trip, signedIn, canAi,
} = {}) {
  const ctx = {
    route: page || 'app',
    active_section: activeSection || null,
    surface: surface || null,
    search_criteria: searchCriteria(searchData),
    trip: trip || null,
    auth: { signed_in: !!signedIn, can_ai: canAi !== false },
  }
  return ctx
}
