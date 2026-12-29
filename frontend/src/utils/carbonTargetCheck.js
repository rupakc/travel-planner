// Did the re-planned trip meet its carbon targets? As sentences.
// `target_check` comes with the POST /api/carbon/trip answer when the
// request carried the re-plan's targets (backend services/carbon_targets.py).
// It is arithmetic on the same figures the card shows. The server sends
// states, kilograms and lever codes; the words are ours.
import { fmtNumber } from '../i18n/format'

const kg0 = (n) => fmtNumber(Math.round(n))
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const LEVER_CODES = new Set([
  'economy_cabin', 'nonstop', 'rail', 'share_rooms', 'public_transport',
  'walk_cycle', 'intercity_rail', 'diet', 'skip_motorised',
])

/** A lever's name in the reader's language (`t` of the results namespace). */
export function leverName(lever, t) {
  const code = lever?.code
  if (code === 'all' && Array.isArray(lever.levers)) {
    return lever.levers.map((l) => leverName(l, t)).filter(Boolean).join(' + ')
  }
  if (!LEVER_CODES.has(code)) return typeof lever?.label === 'string' ? lever.label : ''
  const diet = lever.params?.diet
  if (code === 'diet' && typeof diet !== 'string') return typeof lever?.label === 'string' ? lever.label : ''
  return t(`carbon.check.lever.${code}`, {
    diet: diet ? t(`carbon.diet.${diet}`, { defaultValue: diet }) : undefined,
    defaultValue: lever.label,
  })
}

/**
 * The verdict as a list of `{ key, text, tone }` (tone: ok | warn | note),
 * empty when there is nothing to say. Never claims more than the check does:
 * "met" is always "by our estimates".
 */
export function targetCheckSentences(check, t) {
  if (!check || typeof check !== 'object') return []
  const out = []
  const total = check.total && typeof check.total === 'object' ? check.total : null
  if (total && num(total.target_kg) !== null) {
    const p = { target: kg0(total.target_kg), actual: kg0(num(total.actual_kg) ?? 0), over: kg0(Math.max(1, num(total.over_kg) ?? 0)) }
    if (total.state === 'met') out.push({ key: 'total', tone: 'ok', text: t('carbon.check.met', p) })
    else if (total.state === 'missed') out.push({ key: 'total', tone: 'warn', text: t('carbon.check.missed', p) })
    else out.push({ key: 'total', tone: 'note', text: t('carbon.check.cannotTell', p) })
  }
  for (const c of Array.isArray(check.categories) ? check.categories : []) {
    if (c?.state !== 'missed' || num(c.target_kg) === null) continue
    out.push({
      key: `cat-${c.key}`,
      tone: 'warn',
      text: t('carbon.check.catMissed', {
        name: t(`carbon.cat.${c.key}`, { defaultValue: c.key }),
        actual: kg0(num(c.actual_kg) ?? 0),
        over: kg0(Math.max(1, num(c.over_kg) ?? 0)),
        target: kg0(c.target_kg),
      }),
    })
  }
  if (!out.length) return []
  const missed = out.some((s) => s.tone === 'warn')
  if (missed && check.reachable === false) {
    const floor = num(check.floor_kg)
    if (floor !== null) out.push({ key: 'unreachable', tone: 'note', text: t('carbon.check.unreachable', { floor: kg0(floor) }) })
  } else if (missed && Array.isArray(check.levers) && check.levers.length) {
    const items = check.levers
      .map((l) => ({ name: leverName(l, t), kg: num(l?.saving_kg) }))
      .filter((l) => l.name && l.kg !== null)
      .map((l) => t('carbon.check.leverItem', { name: l.name, kg: kg0(l.kg) }))
    if (items.length) out.push({ key: 'levers', tone: 'note', text: t('carbon.check.levers', { levers: items.join('; ') }) })
  }
  if (Array.isArray(check.left_out) && check.left_out.length) {
    out.push({ key: 'left-out', tone: 'note', text: t('carbon.check.leftOut') })
  }
  if (Array.isArray(check.flight_methods) && check.flight_methods.length > 1) {
    out.push({ key: 'mixed', tone: 'note', text: t('carbon.check.mixedFlights') })
  }
  return out
}
