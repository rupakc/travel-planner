// The one place that decides whether stored evidence earns a "Verified" or an
// "Official" mark. Pure and defensive: malformed input is never verified.
//
// Saved trips and cached results outlive the rules that judged them. Older
// backends said "verified" on one source plus an AI that had read the same
// search results, so the claim is checked against its evidence here instead of
// being repeated.

const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v)

// Checks that read an outside website. The AI cross-check judges the same
// search results, and `reference` is one named source (a live fare).
const WEBSITE_CHECKS = new Set(['link', 'web_search', 'official_source'])

/** Number of different websites that confirm an item. */
function websites(verifiers) {
  const passed = verifiers.filter((x) => isObj(x) && x.status === 'pass' && WEBSITE_CHECKS.has(x.id))
  if (passed.some((x) => Array.isArray(x.sites))) {
    return new Set(passed.flatMap((x) => (Array.isArray(x.sites) ? x.sites : []))).size
  }
  // Before `sites` existed each check named one website, never the same twice
  return new Set(passed.map((x) => x.id)).size
}

/** An item is verified: the backend says so and two websites back it. */
export function isItemVerified(v) {
  return isObj(v) && v.pending !== true && v.status === 'verified'
    && Array.isArray(v.verifiers) && websites(v.verifiers) >= 2
}

/** The rule set that needs two websites, or the authority's own record. */
const SECTION_RULES = 2
const isCurrent = (v) => isObj(v) && v.pending !== true && Number(v.rules) >= SECTION_RULES

export const isSectionVerified = (v) => isCurrent(v) && v.level === 'verified'
export const isSectionOfficial = (v) => isCurrent(v) && v.authority === 'official'
