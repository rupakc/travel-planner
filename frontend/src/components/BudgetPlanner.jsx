import { useState, useRef, useEffect } from 'react'
import { Wallet, ChevronDown, RotateCcw, Loader2, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { fmtNumber } from '../i18n/format'
import { fitBasis } from '../utils/budgetPlanner'

const usd = (n) => fmtNumber(Math.round(Number(n) || 0), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

// Literal class names so Tailwind keeps them; hues match CostBreakdown
const CATEGORIES = [
  { key: 'flights', bar: 'bg-sky-500', accent: 'accent-sky-500' },
  { key: 'stay', bar: 'bg-purple-500', accent: 'accent-purple-500' },
  { key: 'activities', bar: 'bg-green-500', accent: 'accent-green-500' },
]
const OTHER_BAR = 'bg-gray-300'
const MIN_HOTELS_FITTING = 3
const NARROW = '(max-width: 639px)'
const ANNOUNCE_DELAY_MS = 500

function fitText(t, key, fit) {
  if (key === 'flights') {
    const { count, total } = fit.flights
    return t('budget.fit.flights', { count: total, fits: count })
  }
  if (key === 'stay') {
    const { count, total } = fit.hotels
    return t('budget.fit.hotels', { count: total, fits: count })
  }
  const n = fit.activities.picked.size
  return t('budget.fit.activities', { count: n, spent: usd(fit.activities.spent) })
}

function announcement(t, key, allocation, fit) {
  const what = fitText(t, key, fit)
  return t('budget.announce', {
    name: t(`budget.announceName.${key}`),
    amount: usd(allocation[key]),
    detail: key === 'activities' ? what.charAt(0).toLowerCase() + what.slice(1) : what,
  })
}

/**
 * Splits the trip budget, which is for the whole party, into shares and
 * shows which loaded results fit each one (every price is compared as a
 * total for all travellers). All state lives in the parent; this only renders.
 */
export default function BudgetPlanner({
  allocation,
  fit,
  onChange,
  onTotalChange,
  onReset,
  showOnlyFits,
  onShowOnlyFitsChange,
  onFindCheaperHotels,
  findingCheaperHotels,
  onReplan,
  embedded = false,
}) {
  const { t } = useTranslation('plan')
  // Expanded on desktop, collapsed on phones; checked once on mount.
  // When embedded, an outer accordion owns collapsing, so the body is always open
  // and the component's own header/toggle is hidden.
  const [open, setOpen] = useState(
    () => !(typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(NARROW)?.matches),
  )
  const expanded = embedded || open
  const [draftTotal, setDraftTotal] = useState(null)
  // Live-region text. Slider moves are announced once the slider settles,
  // from the props as they are then; Reset and total edits right away.
  const [announced, setAnnounced] = useState('')
  const announceTimer = useRef(null)
  const latest = useRef({ allocation, fit })
  useEffect(() => { latest.current = { allocation, fit } })
  useEffect(() => () => clearTimeout(announceTimer.current), [])
  const announceNow = (message) => {
    clearTimeout(announceTimer.current)
    setAnnounced(message)
  }
  const announceLater = (key) => {
    clearTimeout(announceTimer.current)
    announceTimer.current = setTimeout(
      () => setAnnounced(announcement(t, key, latest.current.allocation, latest.current.fit)),
      ANNOUNCE_DELAY_MS,
    )
  }

  const total = allocation.flights + allocation.stay + allocation.activities + allocation.other
  const parts = [...CATEGORIES.map((c) => ({ ...c, amount: allocation[c.key] })), { key: 'other', bar: OTHER_BAR, amount: allocation.other }].map((p) => ({ ...p, label: t(p.key === 'other' ? 'budget.else' : `budget.cat.${p.key}`) }))
  // The nightly rate per room that still fits the stay share
  const maxNightly = fit.nights > 0 ? Math.floor(allocation.stay / (fit.nights * (fit.rooms || 1))) : 0
  const offerCheaperHotels = fit.hotels.count < MIN_HOTELS_FITTING && maxNightly >= 1
  const basis = fitBasis(fit)

  const commitTotal = () => {
    if (draftTotal === null) return
    const n = Number(draftTotal)
    setDraftTotal(null)
    if (draftTotal.trim() !== '' && Number.isFinite(n) && n > 0 && Math.round(n) !== total) {
      onTotalChange(Math.round(n))
      announceNow(t('budget.totalSet', { amount: usd(n) }))
    }
  }

  return (
    <section className={embedded ? 'p-4' : 'bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 p-4'} aria-labelledby={embedded ? undefined : 'budget-planner-heading'}>
      {!embedded && (
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          data-tid="plan.budget-toggle"
          aria-expanded={open}
          aria-controls={open ? 'budget-planner-body' : undefined}
          className="w-full flex items-center gap-2 text-left rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
        >
          <span className="w-7 h-7 shrink-0 rounded-lg bg-gradient-to-br from-sky-500 to-purple-500 flex items-center justify-center">
            <Wallet size={14} className="text-white" />
          </span>
          <span className="min-w-0 flex-1">
            <span id="budget-planner-heading" className="block text-sm font-bold text-gray-800">{t('budget.title')}</span>
            <span className="block text-xs text-gray-500">{t('budget.subtitle')}</span>
          </span>
          <ChevronDown size={16} className={`shrink-0 text-gray-400 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
      )}

      {expanded && (
        <div id="budget-planner-body" className={embedded ? undefined : 'mt-3'}>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <label htmlFor="budget-planner-total" className="text-xs font-semibold text-gray-600">{t('budget.total')}</label>
            <div className="flex items-center gap-1">
              <span className="text-sm text-gray-500" aria-hidden="true">$</span>
              <input
                id="budget-planner-total"
                data-tid="plan.budget-total"
                type="number"
                min="1"
                inputMode="numeric"
                value={draftTotal ?? String(total)}
                onChange={(e) => setDraftTotal(e.target.value)}
                onBlur={commitTotal}
                onKeyDown={(e) => { if (e.key === 'Enter') commitTotal() }}
                className="w-28 px-2 py-1 text-sm font-semibold text-gray-900 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-500"
              />
            </div>
            <span className="text-xs text-gray-600" data-testid="budget-covers">
              {t('budget.forParty', { count: fit.travellers || 1 })}
              {(fit.travellers || 1) > 1 && total > 0 && <> · {t('budget.eachPerson', { amount: usd(total / fit.travellers) })}</>}
            </span>
            <button
              type="button"
              data-tid="plan.budget-reset"
              onClick={() => { onReset(); announceNow(t('budget.resetDone')) }}
              className="ml-auto flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border bg-white text-gray-600 border-gray-200 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
            >
              <RotateCcw size={11} /> {t('budget.reset')}
            </button>
          </div>

          <div
            className="mt-3 flex h-2.5 rounded-full overflow-hidden bg-gray-100 gap-px"
            role="img"
            aria-label={parts.map((p) => `${p.label} ${usd(p.amount)}`).join(', ')}
          >
            {parts.map((p) => (
              <div key={p.key} className={p.bar} style={{ width: `${total > 0 ? (p.amount / total) * 100 : 0}%` }} />
            ))}
          </div>

          <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-4">
            {CATEGORIES.map((c) => {
              const id = `budget-planner-${c.key}`
              return (
                <div key={c.key} className="min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor={id} className="flex items-center gap-1.5 text-xs font-semibold text-gray-700">
                      <span className={`w-2 h-2 rounded-full ${c.bar}`} aria-hidden="true" />
                      {t(`budget.cat.${c.key}`)}
                    </label>
                    <span className="text-sm font-bold text-gray-900 tabular-nums">{usd(allocation[c.key])}</span>
                  </div>
                  <input
                    id={id}
                    data-key={c.key}
                    data-tid={`plan.budget-slider-${c.key}`}
                    type="range"
                    min="0"
                    max={total}
                    step="10"
                    value={allocation[c.key]}
                    aria-valuetext={t('budget.valueText', { amount: usd(allocation[c.key]), noun: t(`budget.noun.${c.key}`) })}
                    onChange={(e) => {
                      announceLater(c.key)
                      onChange(c.key, Number(e.target.value))
                    }}
                    className={`w-full mt-1 cursor-pointer ${c.accent}`}
                  />
                  <p className="text-xs text-gray-500">{fitText(t, c.key, fit)}</p>
                  {c.key === 'stay' && offerCheaperHotels && (
                    <button
                      type="button"
                      data-tid="plan.budget-cheaper-hotels"
                      onClick={() => onFindCheaperHotels(maxNightly)}
                      disabled={findingCheaperHotels}
                      className="mt-1.5 flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border bg-purple-50 text-purple-700 border-purple-200 hover:bg-purple-100 disabled:opacity-60 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-purple-500"
                    >
                      {findingCheaperHotels ? <><Loader2 size={11} className="animate-spin" /> {t('budget.findingCheaper')}</> : t('budget.cheaper')}
                    </button>
                  )}
                </div>
              )
            })}
          </div>

          <div className="mt-3 flex items-center justify-between gap-2 border-t border-gray-100 pt-2">
            <span className="flex items-center gap-1.5 text-xs text-gray-700 min-w-0">
              <span className={`w-2 h-2 shrink-0 rounded-full ${OTHER_BAR}`} aria-hidden="true" />
              <span className="font-semibold">{t('budget.else')}</span>
              <span className="text-gray-400 truncate">{t('budget.elseHint')}</span>
            </span>
            <span className="text-sm font-bold text-gray-900 tabular-nums">{usd(allocation.other)}</span>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              role="switch"
              data-tid="plan.budget-only-fits"
              aria-checked={showOnlyFits}
              onClick={() => onShowOnlyFitsChange(!showOnlyFits)}
              className="flex items-center gap-2 text-xs font-semibold text-gray-700 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
            >
              <span className={`relative inline-block w-8 h-4 rounded-full transition-colors ${showOnlyFits ? 'bg-teal-600' : 'bg-gray-300'}`} aria-hidden="true">
                <span className={`absolute top-0.5 w-3 h-3 rounded-full bg-white shadow transition-all ${showOnlyFits ? 'left-4' : 'left-0.5'}`} />
              </span>
              {t('budget.onlyFits')}
            </button>
            {onReplan && (
              <button
                type="button"
                data-tid="plan.budget-replan"
                onClick={onReplan}
                className="ml-auto flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-teal-700 text-teal-50 hover:bg-teal-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
              >
                <RefreshCw size={12} /> {t('budget.replan')}
              </button>
            )}
          </div>
          {onReplan && (
            <p className="mt-1.5 text-[11px] text-gray-400">{t('budget.replanHint')}</p>
          )}
          {/* What "fits" rests on: plain sentences, no badge. Shown whenever a
              judged price was written by AI (every hotel and activity price is). */}
          {basis.estimated > 0 && (
            <p className="mt-2 text-xs text-gray-600" data-testid="budget-basis">{t('budget.basis', { count: fit.travellers || 1 })}</p>
          )}
          {basis.unknown > 0 && (
            <p className="mt-1 text-xs text-gray-600" data-testid="budget-unpriced">{t('budget.unpriced', { count: basis.unknown })}</p>
          )}
        </div>
      )}

      <p aria-live="polite" className="sr-only">{announced}</p>
    </section>
  )
}
