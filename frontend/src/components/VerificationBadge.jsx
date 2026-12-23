import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { BadgeCheck, CircleCheck, CircleX, Info, Loader2, Landmark, ShieldAlert, ShieldQuestion, ExternalLink, Sparkles } from 'lucide-react'
import { safeUrl } from '../utils/planPrint'
import { fmtDate } from '../i18n/format'

// Per-level chip look. The chip is deliberately short (icon + short text) so
// section headers don't wrap on a phone; the full label is in the popover.
const LEVELS = {
  verified:   { Icon: BadgeCheck,    chip: 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100' },
  partial:    { Icon: ShieldQuestion, chip: 'bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100' },
  unverified: { Icon: Sparkles,      chip: 'bg-gray-100 text-gray-600 border-gray-200 hover:bg-gray-200' },
  conflict:   { Icon: ShieldAlert,   chip: 'bg-rose-50 text-rose-700 border-rose-200 hover:bg-rose-100' },
}
const PENDING_CHIP = 'bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100'
// Distinct, more authoritative look for a government / embassy / tourism-board
// backed section (verification.authority === 'official').
const OFFICIAL_CHIP = 'bg-teal-50 text-teal-700 border-teal-200 hover:bg-teal-100'

// An ISO (or ISO-prefixed) date → a short localized day, or '' when unusable.
const officialAsOf = (d) => (typeof d === 'string' && /^\d{4}-\d{2}-\d{2}/.test(d)
  ? fmtDate(`${d.slice(0, 10)}T12:00:00`, { year: 'numeric', month: 'short', day: 'numeric' })
  : '')
const CHECK_ICONS = {
  pass: { Icon: CircleCheck, cls: 'text-emerald-600' },
  fail: { Icon: CircleX, cls: 'text-rose-600' },
  info: { Icon: Info, cls: 'text-gray-400' },
}

const POPOVER_WIDTH = 288
const MARGIN = 8
const GAP = 6
const MAX_HEIGHT = 320
const MIN_BELOW = 200

// Fixed placement under the chip (flipped above when cramped), kept on screen.
function placement(rect, vw, vh) {
  const below = vh - rect.bottom - GAP - MARGIN
  const above = rect.top - GAP - MARGIN
  const up = below < MIN_BELOW && above > below
  const width = Math.min(POPOVER_WIDTH, vw - 2 * MARGIN)
  const left = Math.max(MARGIN, Math.min(rect.right - width, vw - MARGIN - width))
  const maxHeight = Math.max(0, Math.min(MAX_HEIGHT, up ? above : below))
  return up
    ? { position: 'fixed', left, width, maxHeight, bottom: vh - rect.top + GAP }
    : { position: 'fixed', left, width, maxHeight, top: rect.bottom + GAP }
}

const offScreen = (r) => r.bottom < 0 || r.top > window.innerHeight || r.right < 0 || r.left > window.innerWidth
const FOCUSABLE = 'a[href], button:not([disabled])'

// Portalled to <body> with fixed positioning because section cards clip
// (overflow-hidden) and keep a transform from their entry animation. Follows
// the chip on scroll/resize and closes when the chip leaves the viewport.
// Exported for the per-item badge (items/ItemVerifiedBadge.jsx), which passes a
// higher `zClass` so its popover also sits above the item detail modal (z-[100]).
export function VerificationPopover({ id, verification, anchorRef, onClose, onDismiss, zClass = 'z-50' }) {
  const { t } = useTranslation('misc')
  const ref = useRef(null)
  const [rect, setRect] = useState(() => anchorRef.current.getBoundingClientRect())

  useEffect(() => { ref.current?.focus({ preventScroll: true }) }, [])
  useEffect(() => {
    const inside = (node) => ref.current?.contains(node) || anchorRef.current?.contains(node)
    const onPress = (e) => { if (!inside(e.target)) onDismiss() }
    const onFocusIn = (e) => { if (e.target instanceof Node && !inside(e.target)) onDismiss() }
    let pending = false
    let frame = 0
    const follow = (e) => {
      if (e.type === 'scroll' && ref.current?.contains(e.target)) return
      if (pending) return
      pending = true
      frame = window.requestAnimationFrame(() => {
        pending = false
        const el = anchorRef.current
        if (!el) return
        const next = el.getBoundingClientRect()
        if (offScreen(next)) onDismiss()
        else setRect(next)
      })
    }
    document.addEventListener('pointerdown', onPress)
    document.addEventListener('mousedown', onPress)
    document.addEventListener('focusin', onFocusIn)
    document.addEventListener('scroll', follow, true)
    window.addEventListener('resize', follow)
    return () => {
      if (pending) window.cancelAnimationFrame(frame)
      document.removeEventListener('pointerdown', onPress)
      document.removeEventListener('mousedown', onPress)
      document.removeEventListener('focusin', onFocusIn)
      document.removeEventListener('scroll', follow, true)
      window.removeEventListener('resize', follow)
    }
  }, [anchorRef, onDismiss])

  const onKeyDown = (e) => {
    e.stopPropagation()
    if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
      return
    }
    if (e.key !== 'Tab') return
    // Tab moves through the links; leaving either end closes the popover and
    // hands focus back to the chip.
    const items = [...ref.current.querySelectorAll(FOCUSABLE)]
    const active = document.activeElement
    const atStart = active === ref.current || active === items[0]
    const atEnd = items.length === 0 || active === items[items.length - 1]
    if (e.shiftKey ? atStart : atEnd) {
      e.preventDefault()
      onClose()
    }
  }

  const checks = Array.isArray(verification.checks) ? verification.checks : []
  return createPortal(
    <div ref={ref} id={id} role="dialog" aria-label={t('verification.dialogAria', { label: verification.label || '' })}
      tabIndex={-1} onKeyDown={onKeyDown} onClick={(e) => e.stopPropagation()}
      style={placement(rect, window.innerWidth, window.innerHeight)}
      className={`${zClass} overflow-y-auto bg-white border border-gray-200 rounded-lg shadow-lg p-3 text-left text-xs text-gray-700 focus:outline-none`}>
      <p className="font-semibold text-sm text-gray-900">{verification.label}</p>
      {typeof verification.confidence === 'number' && verification.confidence > 0 && verification.confidence < 1 && (
        <p className="mt-0.5 text-[11px] font-medium text-gray-500">{t('verification.confidence', { score: verification.confidence.toFixed(2) })}</p>
      )}
      {verification.summary && <p className="mt-1 text-gray-600">{verification.summary}</p>}
      {checks.length > 0 && (
        <ul className="mt-2 space-y-2">
          {checks.map((c, i) => {
            const status = CHECK_ICONS[c.status] ? c.status : 'info'
            const { Icon, cls } = CHECK_ICONS[status]
            const href = safeUrl(c.url)
            return (
              <li key={i} className="flex items-start gap-2">
                <Icon size={14} className={`${cls} mt-0.5 shrink-0`} aria-hidden="true" />
                <div className="min-w-0">
                  <p className="font-medium text-gray-800"><span className="sr-only">{t(`verification.check.${status}`)}: </span>{c.label}</p>
                  {c.detail && <p className="text-gray-500">{c.detail}</p>}
                  {href && (
                    <a href={href} data-tid="verification.source" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-indigo-600 hover:text-indigo-800 underline break-all">
                      <ExternalLink size={10} aria-hidden="true" /> {t('verification.source')}
                    </a>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>,
    document.body,
  )
}

// The verification chip shows in EVERY section header, for every level — this is
// how the traveller sees how trustworthy each section is (and the confidence
// score), so it is never hidden. `showUnverified` is kept for call-site
// compatibility and no longer gates rendering.
export default function VerificationBadge({ verification, showUnverified = false }) {
  const { t } = useTranslation('misc')
  const [open, setOpen] = useState(false)
  const buttonRef = useRef(null)
  const id = useId()
  const close = useCallback(() => { setOpen(false); buttonRef.current?.focus({ preventScroll: true }) }, [])
  const dismiss = useCallback(() => setOpen(false), [])
  if (!verification || typeof verification !== 'object') return null

  const levelKey = LEVELS[verification.level] ? verification.level : 'unverified'
  const level = LEVELS[levelKey]
  const levelText = t(`verification.level.${levelKey}`)
  const pending = verification.pending === true
  // An official section (government / embassy / tourism-board source via the
  // crawler) gets a distinct, more authoritative chip with an "as of" date,
  // instead of the generic level label. Additive & back-compat: an older
  // backend sends no `authority`, so this never fires there.
  const official = !pending && verification.authority === 'official'
  const Icon = pending ? Loader2 : (official ? Landmark : level.Icon)
  const chipClass = pending ? PENDING_CHIP : (official ? OFFICIAL_CHIP : level.chip)
  // Show the confidence score right on the chip for a not-fully-verified section
  // (e.g. "Partly verified · 0.72", "AI-generated · 0.20"), so trust is visible
  // at a glance, not only inside the popover.
  const conf = verification.confidence
  const showConf = !pending && !official && typeof conf === 'number' && conf > 0 && conf < 1
  const asOf = official ? officialAsOf(verification.as_of) : ''
  const baseLabel = official ? t('verification.official') : (verification.label || levelText)
  const chipLabel = pending
    ? t('verification.checking')
    : official
      ? (asOf ? `${baseLabel} · ${t('verification.asOf', { date: asOf })}` : baseLabel)
      : (showConf ? `${baseLabel} · ${conf.toFixed(2)}` : baseLabel)
  return (
    <span className="inline-flex shrink-0" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <button ref={buttonRef} type="button" data-tid="verification.badge" aria-expanded={open} aria-controls={open ? id : undefined} aria-haspopup="dialog"
        aria-label={pending ? t('verification.checkingAria') : t('verification.detailsAria', { label: baseLabel })}
        title={verification.label}
        onClick={() => setOpen((o) => !o)}
        className={`inline-flex items-center gap-1 whitespace-nowrap text-xs font-medium border px-2 py-0.5 rounded-full transition-colors ${chipClass}`}>
        <Icon size={11} className={pending ? 'animate-spin' : ''} aria-hidden="true" />
        <span>{chipLabel}</span>
      </button>
      {open && <VerificationPopover id={id} verification={verification} anchorRef={buttonRef} onClose={close} onDismiss={dismiss} />}
    </span>
  )
}

// One-line rose banner for a section-level conflict (Visa / Emergency bodies).
export function VerificationConflictBanner({ verification }) {
  const { t } = useTranslation('misc')
  if (verification?.level !== 'conflict') return null
  const link = (verification.checks || []).map((c) => c.status === 'fail' ? safeUrl(c.url) : null).find(Boolean)
  return (
    <div role="status" className="flex items-start gap-2 text-xs text-rose-800 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
      <ShieldAlert size={14} className="shrink-0 mt-0.5" aria-hidden="true" />
      <span>
        {verification.summary}
        {link && <> <a href={link} data-tid="verification.official-site" target="_blank" rel="noopener noreferrer" className="underline font-medium">{t('verification.officialSite')}</a></>}
      </span>
    </div>
  )
}

// Small "Found online" tag for items whose link was confirmed by enrichment.
export function FoundOnlineBadge({ item }) {
  const { t } = useTranslation('misc')
  if (item?.link_verified !== true) return null
  return (
    <span title={t('verification.foundOnlineTitle')} className="inline-flex items-center gap-1 text-xs bg-emerald-50 text-emerald-700 border border-emerald-200 rounded-full px-2 py-0.5">
      <BadgeCheck size={10} aria-hidden="true" /> {t('verification.foundOnline')}
    </span>
  )
}
