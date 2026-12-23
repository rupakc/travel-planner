import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { Check, CalendarClock } from 'lucide-react'

export const PHASES = ['dreaming', 'planning', 'ready', 'on_the_road', 'memories']

const MENU_WIDTH = 256 // w-64
const MARGIN = 8
const GAP = 8 // was mt-2
const MAX_HEIGHT = 360
const MIN_BELOW = 220

// Fixed placement under the chip (flipped above when cramped), kept on screen.
function placement(rect, vw, vh) {
  const below = vh - rect.bottom - GAP - MARGIN
  const above = rect.top - GAP - MARGIN
  const up = below < MIN_BELOW && above > below
  const width = Math.min(MENU_WIDTH, vw - 2 * MARGIN)
  const left = Math.max(MARGIN, Math.min(rect.left, vw - MARGIN - width))
  const maxHeight = Math.max(0, Math.min(MAX_HEIGHT, up ? above : below))
  return up
    ? { position: 'fixed', left, width, maxHeight, bottom: vh - rect.top + GAP }
    : { position: 'fixed', left, width, maxHeight, top: rect.bottom + GAP }
}

const offScreen = (r) => r.bottom < 0 || r.top > window.innerHeight || r.right < 0 || r.left > window.innerWidth

// The phase chip's menu: pick a stage by hand (an override), or go back to the
// stage the dates give ("Follow my dates", only while an override is set).
// Escape or a click outside closes it; focus starts on the current stage.
//
// Portalled to <body> with fixed positioning (anchored to the chip via
// `anchorRef`) so it escapes the header's backdrop-blur stacking context — an
// `absolute z-30` menu was trapped inside it and landed below (or above) later
// tab content that forms its own stacking context (the transform-animated
// panels). It follows the chip on scroll/resize and closes when the chip
// scrolls off screen.
export default function PhaseMenu({ phase, manual, onPick, onFollow, onClose, anchorRef }) {
  const { t } = useTranslation(['trip', 'journey'])
  const ref = useRef(null)
  const [rect, setRect] = useState(() => anchorRef?.current?.getBoundingClientRect() ?? null)

  useEffect(() => {
    const menu = ref.current
    menu?.querySelector('[aria-checked="true"]')?.focus()
    const inside = (node) => menu?.contains(node) || anchorRef?.current?.contains(node)
    const onDoc = (e) => { if (!inside(e.target)) onClose() }
    document.addEventListener('mousedown', onDoc)

    // Follow the chip on scroll/resize; close if it scrolls out of view.
    let pending = false
    let frame = 0
    const follow = (e) => {
      if (e?.type === 'scroll' && menu?.contains(e.target)) return
      if (pending) return
      pending = true
      frame = window.requestAnimationFrame(() => {
        pending = false
        const el = anchorRef?.current
        if (!el) return
        const next = el.getBoundingClientRect()
        if (offScreen(next)) onClose()
        else setRect(next)
      })
    }
    document.addEventListener('scroll', follow, true)
    window.addEventListener('resize', follow)
    return () => {
      if (pending) window.cancelAnimationFrame(frame)
      document.removeEventListener('mousedown', onDoc)
      document.removeEventListener('scroll', follow, true)
      window.removeEventListener('resize', follow)
    }
  }, [onClose, anchorRef])

  // When the menu closes with focus inside it (Escape, a pick), focus goes back
  // to the chip. A layout-effect cleanup runs while the menu is still in the DOM.
  useLayoutEffect(() => {
    const menu = ref.current
    return () => {
      if (menu && menu.contains(document.activeElement)) {
        document.querySelector('[data-tid="trip.phase"]')?.focus()
      }
    }
  }, [])

  const onKey = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); onClose(); return }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const items = [...ref.current.querySelectorAll('[role^="menuitem"]:not([disabled])')]
    const at = items.indexOf(document.activeElement)
    const next = e.key === 'ArrowDown' ? (at + 1) % items.length : (at - 1 + items.length) % items.length
    items[next]?.focus()
  }

  const item = 'flex w-full min-h-[44px] items-center gap-2 px-3 text-left text-sm rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600'

  const menu = (
    <div
      ref={ref}
      role="menu"
      aria-label={t('phaseMenu.title')}
      data-tid="trip.phaseMenu"
      onKeyDown={onKey}
      style={rect ? placement(rect, window.innerWidth, window.innerHeight) : { position: 'fixed', top: MARGIN, left: MARGIN, width: MENU_WIDTH }}
      className="fixed z-50 w-64 max-w-[calc(100vw-1rem)] overflow-y-auto rounded-xl border border-gray-200 bg-white p-1.5 shadow-lg"
    >
      <p className="px-3 pb-1 pt-1.5 text-xs font-semibold uppercase tracking-wide text-gray-500">{t('phaseMenu.title')}</p>
      {PHASES.map((p) => {
        const current = p === phase
        return (
          <button
            key={p}
            type="button"
            role="menuitemradio"
            aria-checked={current}
            data-tid={`trip.phaseMenu.${p}`}
            onClick={() => onPick(p)}
            className={`${item} ${current ? 'font-semibold text-teal-800 bg-teal-50' : 'text-gray-700 hover:bg-gray-50'}`}
          >
            <span className="w-4 shrink-0">{current && <Check size={16} aria-hidden="true" />}</span>
            {t(`journey:phases.${p}`)}
          </button>
        )
      })}
      <div className="my-1 border-t border-gray-100" role="separator" />
      <button
        type="button"
        role="menuitem"
        disabled={!manual}
        data-tid="trip.phaseMenu.follow"
        onClick={onFollow}
        className={`${item} text-gray-700 hover:bg-gray-50 disabled:cursor-default disabled:opacity-50 disabled:hover:bg-transparent`}
      >
        <CalendarClock size={16} className="shrink-0" aria-hidden="true" />
        <span>
          <span className="block">{t('phaseMenu.follow')}</span>
          <span className="block text-xs text-gray-500">{t('phaseMenu.followHint')}</span>
        </span>
      </button>
    </div>
  )

  return createPortal(menu, document.body)
}
