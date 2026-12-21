import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import {
  X, Plane, Hotel, MapPin, Footprints, PartyPopper, Package,
  ExternalLink, Check, Plus, Dot,
} from 'lucide-react'
import ItemHero from './items/ItemHero'
import ItemVerifiedBadge from './items/ItemVerifiedBadge'

// Accent → literal Tailwind classes. Built as a static map (never a dynamic
// `bg-${accent}-50` string) so Tailwind's JIT keeps every class. Any unknown
// accent falls back to teal.
const ACCENTS = {
  teal:    { badge: 'bg-teal-100 text-teal-800 dark:bg-teal-900/40 dark:text-teal-200',       tint: 'bg-teal-50 dark:bg-teal-900/20',       icon: 'text-teal-600 dark:text-teal-300',       chip: 'bg-teal-50 text-teal-700 dark:bg-teal-900/30 dark:text-teal-200',       book: 'text-teal-700 border-teal-300 hover:bg-teal-50 dark:text-teal-200 dark:border-teal-700 dark:hover:bg-teal-900/30' },
  sky:     { badge: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200',           tint: 'bg-sky-50 dark:bg-sky-900/20',         icon: 'text-sky-600 dark:text-sky-300',         chip: 'bg-sky-50 text-sky-700 dark:bg-sky-900/30 dark:text-sky-200',           book: 'text-sky-700 border-sky-300 hover:bg-sky-50 dark:text-sky-200 dark:border-sky-700 dark:hover:bg-sky-900/30' },
  purple:  { badge: 'bg-purple-100 text-purple-800 dark:bg-purple-900/40 dark:text-purple-200', tint: 'bg-purple-50 dark:bg-purple-900/20', icon: 'text-purple-600 dark:text-purple-300', chip: 'bg-purple-50 text-purple-700 dark:bg-purple-900/30 dark:text-purple-200', book: 'text-purple-700 border-purple-300 hover:bg-purple-50 dark:text-purple-200 dark:border-purple-700 dark:hover:bg-purple-900/30' },
  green:   { badge: 'bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-200',    tint: 'bg-green-50 dark:bg-green-900/20',     icon: 'text-green-600 dark:text-green-300',     chip: 'bg-green-50 text-green-700 dark:bg-green-900/30 dark:text-green-200',     book: 'text-green-700 border-green-300 hover:bg-green-50 dark:text-green-200 dark:border-green-700 dark:hover:bg-green-900/30' },
  pink:    { badge: 'bg-pink-100 text-pink-800 dark:bg-pink-900/40 dark:text-pink-200',        tint: 'bg-pink-50 dark:bg-pink-900/20',       icon: 'text-pink-600 dark:text-pink-300',       chip: 'bg-pink-50 text-pink-700 dark:bg-pink-900/30 dark:text-pink-200',       book: 'text-pink-700 border-pink-300 hover:bg-pink-50 dark:text-pink-200 dark:border-pink-700 dark:hover:bg-pink-900/30' },
  cyan:    { badge: 'bg-cyan-100 text-cyan-800 dark:bg-cyan-900/40 dark:text-cyan-200',        tint: 'bg-cyan-50 dark:bg-cyan-900/20',       icon: 'text-cyan-600 dark:text-cyan-300',       chip: 'bg-cyan-50 text-cyan-700 dark:bg-cyan-900/30 dark:text-cyan-200',       book: 'text-cyan-700 border-cyan-300 hover:bg-cyan-50 dark:text-cyan-200 dark:border-cyan-700 dark:hover:bg-cyan-900/30' },
  amber:   { badge: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200',    tint: 'bg-amber-50 dark:bg-amber-900/20',     icon: 'text-amber-600 dark:text-amber-300',     chip: 'bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-200',     book: 'text-amber-700 border-amber-300 hover:bg-amber-50 dark:text-amber-200 dark:border-amber-700 dark:hover:bg-amber-900/30' },
  fuchsia: { badge: 'bg-fuchsia-100 text-fuchsia-800 dark:bg-fuchsia-900/40 dark:text-fuchsia-200', tint: 'bg-fuchsia-50 dark:bg-fuchsia-900/20', icon: 'text-fuchsia-600 dark:text-fuchsia-300', chip: 'bg-fuchsia-50 text-fuchsia-700 dark:bg-fuchsia-900/30 dark:text-fuchsia-200', book: 'text-fuchsia-700 border-fuchsia-300 hover:bg-fuchsia-50 dark:text-fuchsia-200 dark:border-fuchsia-700 dark:hover:bg-fuchsia-900/30' },
  orange:  { badge: 'bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-200', tint: 'bg-orange-50 dark:bg-orange-900/20',  icon: 'text-orange-600 dark:text-orange-300',   chip: 'bg-orange-50 text-orange-700 dark:bg-orange-900/30 dark:text-orange-200',  book: 'text-orange-700 border-orange-300 hover:bg-orange-50 dark:text-orange-200 dark:border-orange-700 dark:hover:bg-orange-900/30' },
  indigo:  { badge: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-900/40 dark:text-indigo-200', tint: 'bg-indigo-50 dark:bg-indigo-900/20',  icon: 'text-indigo-600 dark:text-indigo-300',   chip: 'bg-indigo-50 text-indigo-700 dark:bg-indigo-900/30 dark:text-indigo-200',  book: 'text-indigo-700 border-indigo-300 hover:bg-indigo-50 dark:text-indigo-200 dark:border-indigo-700 dark:hover:bg-indigo-900/30' },
}

const KIND_ICON = {
  flight: Plane,
  hotel: Hotel,
  activity: MapPin,
  place: MapPin,
  walkingTour: Footprints,
  event: PartyPopper,
  package: Package,
}

const isHttpUrl = (u) =>
  typeof u === 'string' && u.trim() !== '' && /^https?:\/\//i.test(u.trim())

// Focusable children of the dialog, in DOM order.
const FOCUSABLE =
  'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])'

/**
 * Content-driven detail modal for any line item (flight, hotel, activity,
 * place, walking tour, event or best-value package). It never imports item
 * types: callers pass a `content` object describing the header, ordered
 * `rows` and an optional pre-validated booking URL.
 *
 * @param {boolean} open                whether the dialog is shown
 * @param {object|null} content         the content descriptor (see repo docs)
 * @param {boolean} isSelected          item is already in the plan
 * @param {() => void} onAddToPlan      toggle the item in the plan
 * @param {() => void} onClose          close the dialog
 */
export default function ItemDetailModal({ open, content, isSelected, onAddToPlan, onClose }) {
  const { t } = useTranslation('common')
  const dialogRef = useRef(null)
  const restoreRef = useRef(null)
  const titleId = useRef(`item-modal-title-${Math.random().toString(36).slice(2)}`).current

  const active = open && !!content

  // Esc to close, focus trap on Tab, focus restore, body scroll lock.
  useEffect(() => {
    if (!active) return undefined

    restoreRef.current = document.activeElement
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    // Move focus into the dialog on open.
    const node = dialogRef.current
    const first = node?.querySelector(FOCUSABLE)
    ;(first || node)?.focus?.()

    const onKeyDown = (e) => {
      // Keys inside another dialog layered above this one (e.g. a verification
      // popover portalled to <body>) belong to that dialog: it closes itself on
      // Escape and manages its own Tab order.
      const other = e.target instanceof Element ? e.target.closest('[role="dialog"]') : null
      if (other && node && other !== node && !node.contains(other)) return
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose?.()
        return
      }
      if (e.key !== 'Tab' || !node) return
      const items = Array.from(node.querySelectorAll(FOCUSABLE)).filter(
        (el) => el.offsetParent !== null || el === document.activeElement,
      )
      if (items.length === 0) {
        e.preventDefault()
        node.focus?.()
        return
      }
      const firstEl = items[0]
      const lastEl = items[items.length - 1]
      if (e.shiftKey && document.activeElement === firstEl) {
        e.preventDefault()
        lastEl.focus()
      } else if (!e.shiftKey && document.activeElement === lastEl) {
        e.preventDefault()
        firstEl.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown, true)
    return () => {
      document.removeEventListener('keydown', onKeyDown, true)
      document.body.style.overflow = prevOverflow
      const restore = restoreRef.current
      if (restore && typeof restore.focus === 'function') restore.focus()
    }
  }, [active, onClose])

  if (!active) return null

  const {
    title, subtitle, kind, accent, rows = [],
    bookingUrl, bookingLabel,
    hero, verification, verificationKind, liveFare,
  } = content

  const theme = ACCENTS[accent] || ACCENTS.teal
  const KindIcon = KIND_ICON[kind] || MapPin
  const showBook = isHttpUrl(bookingUrl)

  // Render into a body-level portal so the overlay escapes any parent stacking
  // context (result cards, transformed ancestors) and the app chrome. The app's
  // FABs and bottom nav sit at z-50; overlays use the z-[100] "top layer" tier so
  // they are always above chrome regardless of where the modal is invoked.
  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center sm:p-4">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/40 backdrop-blur-sm"
        onClick={onClose}
        data-tid="modal.backdrop"
        aria-hidden="true"
      />

      {/* Dialog — bottom-sheet on mobile, centered card on sm+ */}
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="relative w-full sm:max-w-lg bg-white dark:bg-gray-900 rounded-t-2xl sm:rounded-2xl shadow-2xl max-h-[88vh] sm:max-h-[85vh] flex flex-col overflow-hidden focus:outline-none"
      >
        {/* Hero (photo or labelled illustration) — fixed aspect, never shifts layout */}
        {hero?.item && (
          <div className="shrink-0 [@media(max-height:560px)]:hidden" data-testid="item-modal-hero">
            <ItemHero item={hero.item} category={hero.category} destination={hero.destination} size="modal" />
          </div>
        )}

        {/* Header */}
        <div className={`shrink-0 px-5 py-4 ${theme.tint} border-b border-gray-200 dark:border-gray-700`}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${theme.badge}`}>
                  <KindIcon size={12} aria-hidden="true" />
                  {t(`enum.kind.${kind}`, { defaultValue: kind || '' })}
                </span>
                <ItemVerifiedBadge verification={verification} kind={verificationKind} liveFare={!!liveFare} subject={title} />
              </div>
              <h2 id={titleId} className="mt-1.5 text-lg font-bold text-gray-900 dark:text-gray-50 leading-snug break-words">
                {title}
              </h2>
              {subtitle && (
                <p className="mt-0.5 text-sm text-gray-500 dark:text-gray-400 break-words">{subtitle}</p>
              )}
            </div>
            <button
              onClick={onClose}
              data-tid="modal.close-x"
              aria-label={t('itemModal.close')}
              className="shrink-0 -mr-1 -mt-1 p-2 min-w-[44px] min-h-[44px] flex items-center justify-center text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 rounded-lg hover:bg-black/5 dark:hover:bg-white/10 transition-colors"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-5 py-4 space-y-5" data-testid="item-modal-body">
          {rows.map((row, i) => (
            <Row key={i} row={row} theme={theme} />
          ))}
        </div>

        {/* Footer */}
        <div className="shrink-0 px-4 py-3 border-t border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/60 flex items-center gap-2">
          <button
            onClick={onAddToPlan}
            data-tid="modal.add-to-plan"
            aria-pressed={!!isSelected}
            className="flex-1 inline-flex items-center justify-center gap-1.5 min-h-[44px] px-4 rounded-xl bg-teal-700 text-white text-sm font-semibold hover:bg-teal-800 active:bg-teal-800 transition-colors"
          >
            {isSelected
              ? (<><Check size={16} aria-hidden="true" /> {t('itemModal.added')}</>)
              : (<><Plus size={16} aria-hidden="true" /> {t('itemModal.addToPlan')}</>)}
          </button>

          {showBook && (
            <a
              href={bookingUrl}
              target="_blank"
              rel="noopener noreferrer"
              data-tid="modal.book"
              className={`inline-flex items-center justify-center gap-1.5 min-h-[44px] px-4 rounded-xl border bg-white dark:bg-transparent text-sm font-semibold transition-colors ${theme.book}`}
            >
              {bookingLabel || t('itemModal.book')}
              <ExternalLink size={14} aria-hidden="true" />
            </a>
          )}

          <button
            onClick={onClose}
            data-tid="modal.close"
            className="inline-flex items-center justify-center min-h-[44px] px-4 rounded-xl border border-gray-300 dark:border-gray-600 text-gray-700 dark:text-gray-200 text-sm font-medium hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
          >
            {t('itemModal.close')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

function Row({ row, theme }) {
  if (!row || typeof row !== 'object') return null

  if (row.type === 'facts') {
    const items = Array.isArray(row.items) ? row.items.filter((f) => f && f.value != null && f.value !== '') : []
    if (items.length === 0) return null
    return (
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5">
        {items.map((f, i) => (
          <div key={i} className="min-w-0">
            <dt className="text-[11px] uppercase tracking-wide text-gray-400 dark:text-gray-500">{f.label}</dt>
            <dd className="text-sm font-medium text-gray-900 dark:text-gray-100 break-words">{f.value}</dd>
          </div>
        ))}
      </dl>
    )
  }

  if (row.type === 'paragraph') {
    if (!row.text) return null
    return (
      <div>
        {row.title && <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 mb-1">{row.title}</h3>}
        <p className="text-sm leading-relaxed text-gray-600 dark:text-gray-300 whitespace-pre-line break-words">{row.text}</p>
      </div>
    )
  }

  if (row.type === 'bullets') {
    const items = Array.isArray(row.items) ? row.items.filter(Boolean) : []
    if (items.length === 0) return null
    return (
      <div>
        {row.title && <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 mb-1.5">{row.title}</h3>}
        <ul className="space-y-1.5">
          {items.map((it, i) => (
            <li key={i} className="flex items-start gap-2 text-sm text-gray-600 dark:text-gray-300">
              <Check size={15} className={`mt-0.5 shrink-0 ${theme.icon}`} aria-hidden="true" />
              <span className="break-words">{it}</span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  if (row.type === 'links') {
    const seen = new Set()
    const items = (Array.isArray(row.items) ? row.items : []).filter((l) => {
      if (!l || !isHttpUrl(l.url) || seen.has(l.url.trim())) return false
      seen.add(l.url.trim())
      return true
    })
    if (items.length === 0) return null
    return (
      <div>
        {row.title && <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 mb-1.5">{row.title}</h3>}
        <div className="grid grid-cols-1 min-[380px]:grid-cols-2 gap-2">
          {items.map((l, i) => (
            <a key={i} href={l.url.trim()} target="_blank" rel="noopener noreferrer"
              data-tid="modal.booking-link" data-provider={l.provider || undefined}
              className={`inline-flex items-center justify-between gap-2 min-h-[44px] px-3 rounded-xl border bg-white dark:bg-transparent text-sm font-semibold transition-colors ${theme.book}`}>
              <span className="min-w-0 break-words text-left">{l.label || l.provider}</span>
              <ExternalLink size={14} className="shrink-0" aria-hidden="true" />
              {row.newTabLabel && <span className="sr-only">{row.newTabLabel}</span>}
            </a>
          ))}
        </div>
      </div>
    )
  }

  if (row.type === 'chips') {
    const items = Array.isArray(row.items) ? row.items.filter(Boolean) : []
    if (items.length === 0) return null
    return (
      <div>
        {row.title && <h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 mb-1.5">{row.title}</h3>}
        <div className="flex flex-wrap gap-1.5">
          {items.map((it, i) => (
            <span key={i} className={`inline-flex items-center gap-0.5 px-2.5 py-1 rounded-full text-xs font-medium ${theme.chip}`}>
              <Dot size={14} className="-mx-1" aria-hidden="true" />{it}
            </span>
          ))}
        </div>
      </div>
    )
  }

  return null
}
