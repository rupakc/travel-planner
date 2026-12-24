// The Trip Health Check's rule-based budget check, as sentences.
// `budget_check` and the `over_budget` finding come from the server's money
// ledger (backend services/trip_cost.py): arithmetic, never an agent's
// opinion. The server sends codes and figures; the words are ours, so they
// follow the reader's language. An older backend sends neither, and nothing
// extra shows.
import i18n from '../i18n'
import { fmtNumber } from '../i18n/format'

const usd0 = (n) => fmtNumber(Math.round(n), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const KEY = { within: 'within', depends: 'depends', may_be_over: 'mayBeOver', over: 'over', cannot_tell: 'cannotTell' }

const PART = { flight: 'flights', itinerary: 'activities', hotel: 'hotel' }

/**
 * The parts of the trip that have no price, named in the reader's language:
 * "the flights", "the hotel", "the stay in Rome" (a city of a multi-city
 * trip with no hotel that can be priced), "activities and meals"; each once.
 * Empty when the server sent no `unknown_parts` (an older one) or a part we
 * have no name for, so the general sentence is used instead of a wrong one.
 */
export function unknownPartNames(check) {
  const parts = Array.isArray(check?.unknown_parts) ? check.unknown_parts : []
  const names = []
  for (const p of parts) {
    const key = PART[p?.kind]
    if (!key) return []
    const city = typeof p.city === 'string' ? p.city.split(',')[0].trim() : ''
    // a city the trip comes to twice: say which stop the stay is
    const repeat = Number.isInteger(p.visit) && Number.isInteger(p.stop)
    if (key === 'hotel' && city) {
      names.push(repeat
        ? i18n.t('sections:tripOptimization.budget.part.stayInStop', { city, stop: p.stop + 1 })
        : i18n.t('sections:tripOptimization.budget.part.stayIn', { city }))
    } else names.push(i18n.t(`sections:tripOptimization.budget.part.${key}`))
  }
  return [...new Set(names)]
}

/** One sentence on how the plan stands against the budget, or null. */
export function budgetCheckSentence(check) {
  if (!check || typeof check !== 'object') return null
  const key = KEY[check.verdict]
  const limit = num(check.limit)
  if (!key || limit === null) return null
  if (key === 'cannotTell') {
    // Say which part has no price when the server names it
    const parts = unknownPartNames(check)
    if (parts.length) {
      return i18n.t('sections:tripOptimization.budget.cannotTellParts', { count: parts.length, limit: usd0(limit), parts: parts.join(', ') })
    }
  }
  const lo = num(check.lo)
  const hi = num(check.hi)
  if (key !== 'cannotTell' && lo === null) return null
  // "over" and "may be over" speak of the cheapest options: the low end
  const cheapestOnly = key === 'over' || key === 'mayBeOver'
  const amount = lo === null ? '' : (cheapestOnly || hi === null || Math.round(hi) === Math.round(lo) ? usd0(lo) : `${usd0(lo)}–${usd0(hi)}`)
  return i18n.t(`sections:tripOptimization.budget.${key}`, { amount, limit: usd0(limit) })
}

/** A rule-based finding in the reader's language (agent findings pass through). */
export function localizeEngineFinding(f) {
  if (!f || typeof f !== 'object' || f.origin !== 'engine' || f.code !== 'over_budget') return f
  const total = num(f.params?.total)
  const limit = num(f.params?.limit)
  if (total === null || limit === null) return f
  const title = i18n.t(`sections:tripOptimization.engine.overBudget.${f.certainty === 'clashes' ? 'titleSure' : 'titleMaybe'}`)
  const detail = i18n.t('sections:tripOptimization.engine.overBudget.detail', { total: usd0(total), limit: usd0(limit) })
  return { ...f, title, detail, issue: detail }
}
