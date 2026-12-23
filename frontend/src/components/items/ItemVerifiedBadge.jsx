import { useCallback, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BadgeCheck, Landmark, Zap } from 'lucide-react'
import { VerificationPopover } from '../VerificationBadge'

// Per-item trust chip (contract C3), POSITIVE-ONLY. The chip shows only when an
// item carries a genuine positive signal; `partial`, `unverified`, `conflict`
// and `pending` render NOTHING, so cards stay calm and absence never reads as
// "bad" (it just means there is nothing extra to vouch for). This supersedes
// the earlier "section-header only, never per line item" rule for positive
// signals (see docs/Verification-Badges.md).
//
// Signal priority (strongest first):
//   official  — status 'verified' AND an official-source verifier / authority
//   verified  — status 'verified' (≥2 independent passes incl. one non-AI)
//   live      — a flight whose fare is a live Google Flights result
//   found     — the listing was found online by name (link_verified)
//
//   verification: { status, passed, total, pending?, authority?: 'official',
//                   verifiers: [{ id, label, status: 'pass'|'fail'|'info',
//                                 detail, url }] }
//
// Absent / malformed / non-positive → renders nothing, so older-backend cards
// stay byte-identical. Links are filtered to http(s) by the popover.
const TIERS = {
  official: { Icon: Landmark,   chip: 'bg-teal-50 text-teal-700 border-teal-200 hover:bg-teal-100' },
  verified: { Icon: BadgeCheck, chip: 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100' },
  live:     { Icon: Zap,        chip: 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100' },
  found:    { Icon: BadgeCheck, chip: 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100' },
}
const VERIFIER_IDS = new Set(['link', 'web_search', 'ai_crosscheck', 'reference', 'official_source'])
const CHECK_STATUS = new Set(['pass', 'fail', 'info'])

const count = (n) => (Number.isFinite(Number(n)) && Number(n) >= 0 ? Math.floor(Number(n)) : null)

/** Normalise a (possibly partial) item verification; null when unusable. */
export function normaliseItemVerification(v) {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return null
  const verifiers = (Array.isArray(v.verifiers) ? v.verifiers : [])
    .filter((x) => x && typeof x === 'object')
    .map((x) => ({
      id: typeof x.id === 'string' ? x.id : null,
      label: typeof x.label === 'string' ? x.label : '',
      status: CHECK_STATUS.has(x.status) ? x.status : 'info',
      detail: typeof x.detail === 'string' ? x.detail : '',
      url: typeof x.url === 'string' ? x.url : null,
    }))
  const pending = v.pending === true
  const STATUSES = new Set(['verified', 'partial', 'unverified', 'conflict'])
  if (!STATUSES.has(v.status) && !pending) return null
  const passedFromList = verifiers.filter((x) => x.status === 'pass').length
  const passed = count(v.passed) ?? passedFromList
  const total = count(v.total) ?? verifiers.filter((x) => x.status !== 'info').length
  const authority = v.authority === 'official'
    || verifiers.some((x) => x.id === 'official_source' && x.status === 'pass')
  return { status: STATUSES.has(v.status) ? v.status : 'unverified', passed, total, pending, verifiers, authority }
}

/**
 * Pick the single positive signal to show for an item, or null for none.
 * @param {object} item  the result item (reads verification / live_fare / link_verified)
 * @param {string} kind  'flight' | 'hotel' | 'activity' | 'place' | 'event'
 */
export function itemSignal(item, kind) {
  if (!item || typeof item !== 'object') return null
  const v = normaliseItemVerification(item.verification)
  if (v && !v.pending && v.status === 'verified') {
    return { tier: v.authority ? 'official' : 'verified', v }
  }
  if (kind === 'flight' && item.live_fare === true) return { tier: 'live', v }
  if (item.link_verified === true) return { tier: 'found', v }
  return null
}

/**
 * Compact per-item positive-only verification chip + popover.
 *
 * @param {object} item     the result item
 * @param {string} kind     'flight' | 'hotel' | 'activity' | 'place' | 'event'
 * @param {string} subject  optional name used in the accessible label
 * @param {'chip'|'icon'} variant  'icon' = icon-only (tight spots)
 */
export default function ItemVerifiedBadge({ item, kind, subject = '', variant = 'chip', className = '' }) {
  const { t } = useTranslation('misc')
  const [open, setOpen] = useState(false)
  const buttonRef = useRef(null)
  const id = useId()
  const close = useCallback(() => { setOpen(false); buttonRef.current?.focus({ preventScroll: true }) }, [])
  const dismiss = useCallback(() => setOpen(false), [])

  const signal = itemSignal(item, kind)
  if (!signal) return null
  const { tier, v } = signal
  const { Icon, chip } = TIERS[tier]

  const label = tier === 'official' ? t('itemVerify.status.official')
    : tier === 'verified' ? t('itemVerify.status.verified')
    : tier === 'live' ? t('itemVerify.live')
    : t('itemVerify.found')

  const realChecks = (tier === 'official' || tier === 'verified') && v
    ? v.verifiers.map((x) => ({
      label: x.label || (VERIFIER_IDS.has(x.id) ? t(`itemVerify.verifier.${x.id}`) : t('itemVerify.verifier.other')),
      status: x.status,
      detail: x.detail,
      url: x.url,
    }))
    : []
  const countText = (tier === 'official' || tier === 'verified') && v && v.total > 0
    ? t('itemVerify.count', { passed: v.passed, total: v.total }) : null

  const notes = []
  if (tier === 'official') notes.push(t('itemVerify.officialNote'))
  if (tier === 'live') notes.push(t('itemVerify.liveNote'))
  if (tier === 'found') notes.push(t('itemVerify.foundNote'))
  if ((tier === 'official' || tier === 'verified') && kind === 'flight') notes.push(t('itemVerify.flightNoteLive'))
  if (tier === 'verified' || tier === 'official') notes.push(t('itemVerify.independentNote'))

  const popover = {
    label: [t('itemVerify.dialogTitle'), countText].filter(Boolean).join(' · '),
    summary: notes.join(' '),
    checks: realChecks,
  }
  const aria = `${[subject, label, countText].filter(Boolean).join(', ')} — ${t('itemVerify.showHow')}`
  const iconOnly = variant === 'icon'

  return (
    <span className={`inline-flex shrink-0 ${className}`} onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <button ref={buttonRef} type="button" data-tid="results.item.verified" data-status={tier}
        aria-expanded={open} aria-controls={open ? id : undefined} aria-haspopup="dialog" aria-label={aria}
        title={countText ? `${label} · ${countText}` : label}
        onClick={() => setOpen((o) => !o)}
        className={iconOnly
          ? `inline-flex items-center justify-center w-6 h-6 rounded-full border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ${chip}`
          : `inline-flex items-center gap-1 whitespace-nowrap text-[11px] font-semibold border px-2 py-0.5 rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ${chip}`}>
        <Icon size={iconOnly ? 13 : 11} aria-hidden="true" />
        {!iconOnly && <span>{label}</span>}
      </button>
      {open && (
        <VerificationPopover id={id} verification={popover} anchorRef={buttonRef} onClose={close} onDismiss={dismiss} zClass="z-[110]" />
      )}
    </span>
  )
}

/**
 * Turn an emergency number's `verified_by` checks into an item verification.
 * Accepts an array of checks ({label|source, status|ok, detail, url}) or an
 * object { status?, checks|verifiers }. Returns null when nothing usable.
 */
export function numberVerification(raw) {
  if (!raw) return null
  const list = Array.isArray(raw) ? raw : (Array.isArray(raw.verifiers) ? raw.verifiers : (Array.isArray(raw.checks) ? raw.checks : null))
  if (!list) return null
  const verifiers = list.filter((c) => c && typeof c === 'object').map((c) => ({
    id: typeof c.id === 'string' ? c.id : null,
    label: c.label || c.source || c.name || '',
    status: CHECK_STATUS.has(c.status) ? c.status : (c.ok === true || c.match === true ? 'pass' : (c.ok === false || c.match === false ? 'fail' : 'info')),
    detail: c.detail || c.note || '',
    url: c.url || c.link || null,
  }))
  if (!verifiers.length) return null
  const passed = verifiers.filter((c) => c.status === 'pass').length
  const failed = verifiers.some((c) => c.status === 'fail')
  const declared = !Array.isArray(raw) && ['verified', 'partial', 'unverified', 'conflict'].includes(raw.status) ? raw.status : null
  const status = declared || (failed && passed ? 'conflict' : passed >= 2 ? 'verified' : passed === 1 ? 'partial' : 'unverified')
  return { status, passed, total: verifiers.filter((c) => c.status !== 'info').length, verifiers }
}
