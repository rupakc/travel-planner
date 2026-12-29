// Layover mini-plan helpers (Layover Details v2).
//
// A layover's pre-fetched plan depends on its duration. The backend computes one
// `<LayoverDetails>` per distinct `(airport_code, bucket)` across every flight
// layover in the search results; the client picks the bucket from the layover's
// own `duration_hours` and reads the matching pre-fetched entry (no network).
//
// Boundaries are half-open hours and MUST match the backend pre-compute and the
// Android client exactly:
//   short    [0, 3)   — airside only (security + one thing)
//   medium   [3, 6)   — a lounge + a meal + a sight inside
//   long     [6, 12)  — maybe exit if transit rules + time allow
//   extended [12, ∞)  — exit / city dash / airport hotel if rules allow
// An unknown/invalid duration falls back to the smallest (safest) plan.
export function layoverBucket(durationHours) {
  const h = Number(durationHours)
  if (!Number.isFinite(h) || h < 3) return 'short'
  if (h < 6) return 'medium'
  if (h < 12) return 'long'
  return 'extended'
}

// Look up the PRE-FETCHED LayoverDetails for a layover out of the already-loaded
// search results, picking the bucket from the layover's own duration. Returns
// the matching `<LayoverDetails>` (with `plan`) for instant render with NO
// network, or `null` on a miss (older saved results, a cache gap) — the caller
// then falls back to the on-demand endpoint. An entry carrying an `error` is a
// miss too, so a stale error is never shown instead of a fresh lookup.
// `prefetch` is the map airport_code -> { buckets: { <bucket>: LayoverDetails } }.
export function pickPrefetchedLayover(prefetch, airportCode, durationHours) {
  if (!prefetch || !airportCode) return null
  const details = prefetch[airportCode]?.buckets?.[layoverBucket(durationHours)]
  return details && !details.error ? details : null
}

// Derive the canonical `selections.layovers` entry (the stored shape, which is
// byte-identical cross-platform: {airport_code, leg_key, title, summary,
// bullets, sources}). The plan is re-derived on open and NEVER stored. The
// backend `plan` is a SUPERSET that ALWAYS populates the v1 fields
// `title`/`summary`/`bullets` (with server-side fallbacks) alongside the v2
// display fields (headline/steps/…), for both the v2 and an older v1 backend —
// so the stored entry reads ONLY those v1 fields. This keeps web byte-identical
// to Android: the same layover stores identically across devices. `ctx` carries
// {airport, leg_key, label}.
export function layoverPlanSelection(ctx, data) {
  const plan = (data && typeof data.plan === 'object' && data.plan) || {}
  return {
    airport_code: ctx.airport,
    leg_key: ctx.leg_key,
    title: plan.title || ctx.label,
    summary: plan.summary || data?.overview || '',
    bullets: Array.isArray(plan.bullets) ? plan.bullets.filter((b) => typeof b === 'string' && b.trim()) : [],
    sources: Array.isArray(data?.sources)
      ? data.sources
          .filter((s) => s?.url)
          .map((s) => ({ title: s.title || null, url: s.url, publisher: s.publisher || null, as_of: s.as_of || null }))
      : [],
  }
}
