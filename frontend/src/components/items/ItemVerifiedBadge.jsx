import { useCallback, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BadgeCheck, Loader2, ShieldAlert, ShieldQuestion, CircleDashed } from 'lucide-react'
import { VerificationPopover } from '../VerificationBadge'

// Per-item trust chip (contract C3). Same visual language as the section-level
// VerificationBadge: a short pill that opens an accessible, portalled popover
// listing every independent verifier (label, pass/fail/note, detail, source).
//
//   verification: { status: 'verified'|'partial'|'unverified'|'conflict',
//                   passed, total, pending?,
//                   verifiers: [{ id, label, status: 'pass'|'fail'|'info', detail, url }] }
//
// Absent / malformed field (older backend) → renders nothing, so cards stay
// byte-identical to before. Links are filtered to http(s) by the popover.
const STATUS = {
  verified:   { Icon: BadgeCheck,     chip: 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100' },
  partial:    { Icon: ShieldQuestion, chip: 'bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100' },
  unverified: { Icon: CircleDashed,   chip: 'bg-gray-50 text-gray-600 border-gray-300 hover:bg-gray-100' },
  conflict:   { Icon: ShieldAlert,    chip: 'bg-rose-50 text-rose-700 border-rose-200 hover:bg-rose-100' },
}
const PENDING_CHIP = 'bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100'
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
  if (!STATUS[v.status] && !pending) return null
  const passedFromList = verifiers.filter((x) => x.status === 'pass').length
  const passed = count(v.passed) ?? passedFromList
  const total = count(v.total) ?? verifiers.filter((x) => x.status !== 'info').length
  return { status: STATUS[v.status] ? v.status : 'unverified', passed, total, pending, verifiers }
}

/**
 * Compact per-item verification chip + popover.
 *
 * @param {object} verification  the item's `verification` (C3); absent → nothing
 * @param {'flight'|'emergencyNumber'|undefined} kind  adds an honest note on what was checked
 * @param {boolean} liveFare     flights: the price is a live fare, not an estimate
 * @param {string} subject       optional name used in the accessible label
 * @param {'chip'|'icon'} variant  'icon' = icon-only (tight spots like emergency numbers)
 */
export default function ItemVerifiedBadge({ verification, kind, liveFare = false, subject = '', variant = 'chip', className = '' }) {
  const { t } = useTranslation('misc')
  const [open, setOpen] = useState(false)
  const buttonRef = useRef(null)
  const id = useId()
  const close = useCallback(() => { setOpen(false); buttonRef.current?.focus({ preventScroll: true }) }, [])
  const dismiss = useCallback(() => setOpen(false), [])
  const v = normaliseItemVerification(verification)
  if (!v) return null

  const statusText = t(`itemVerify.status.${v.status}`)
  const countText = v.total > 0 ? t('itemVerify.count', { passed: v.passed, total: v.total }) : null
  const label = v.pending ? t('itemVerify.checking') : statusText
  const { Icon: StatusIcon, chip } = STATUS[v.status]
  const Icon = v.pending ? Loader2 : StatusIcon

  const notes = []
  if (kind === 'flight') notes.push(t(liveFare ? 'itemVerify.flightNoteLive' : 'itemVerify.flightNote'))
  if (kind === 'emergencyNumber') notes.push(t('itemVerify.numberNote'))
  if (v.status === 'unverified' && !v.pending) notes.push(t('itemVerify.unverifiedNote'))
  if (v.status === 'conflict') notes.push(t('itemVerify.conflictNote'))
  if (v.status !== 'unverified' && !v.pending) notes.push(t('itemVerify.independentNote'))

  const popover = {
    label: [t('itemVerify.dialogTitle'), countText].filter(Boolean).join(' · '),
    summary: notes.join(' '),
    checks: v.verifiers.map((x) => ({
      label: x.label || (VERIFIER_IDS.has(x.id) ? t(`itemVerify.verifier.${x.id}`) : t('itemVerify.verifier.other')),
      status: x.status,
      detail: x.detail,
      url: x.url,
    })),
  }
  const aria = `${[subject, label, countText].filter(Boolean).join(', ')} — ${t('itemVerify.showHow')}`
  const iconOnly = variant === 'icon'

  return (
    <span className={`inline-flex shrink-0 ${className}`} onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <button ref={buttonRef} type="button" data-tid="results.item.verified" data-status={v.pending ? 'pending' : v.status}
        aria-expanded={open} aria-controls={open ? id : undefined} aria-haspopup="dialog" aria-label={aria}
        title={countText ? `${label} · ${countText}` : label}
        onClick={() => setOpen((o) => !o)}
        className={iconOnly
          ? `inline-flex items-center justify-center w-6 h-6 rounded-full border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ${v.pending ? PENDING_CHIP : chip}`
          : `inline-flex items-center gap-1 whitespace-nowrap text-[11px] font-semibold border px-2 py-0.5 rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ${v.pending ? PENDING_CHIP : chip}`}>
        <Icon size={iconOnly ? 13 : 11} className={v.pending ? 'animate-spin' : ''} aria-hidden="true" />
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
  const declared = !Array.isArray(raw) && STATUS[raw.status] ? raw.status : null
  const status = declared || (failed && passed ? 'conflict' : passed >= 2 ? 'verified' : passed === 1 ? 'partial' : 'unverified')
  return { status, passed, total: verifiers.filter((c) => c.status !== 'info').length, verifiers }
}
