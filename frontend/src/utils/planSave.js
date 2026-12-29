import { responseErrorInfo } from './httpError'

// Reasons a plan can't be saved that the person can act on; their text is in
// the `errors` namespace. Anything else shows the surface's own "failed" text.
const LIMITS = new Set(['plan_too_large', 'plan_limit', 'plan_storage_full'])

/** Why the server refused to save a plan: one of LIMITS, else `fallback`. */
export async function saveFailure(response, fallback = 'failed') {
  const { code } = await responseErrorInfo(response)
  return LIMITS.has(code) ? code : fallback
}

export const isPlanLimit = (msg) => LIMITS.has(msg)
