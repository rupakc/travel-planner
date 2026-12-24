import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Target, RotateCcw, RefreshCw, Sparkles } from 'lucide-react'
import { fmtNumber } from '../i18n/format'
import { leverName } from '../utils/carbonTargetCheck'
import {
  plannerCategories, targetsFor, sumOf, positionFor, positionsForTotal, reductionOf,
  replanPatch, appetiteBand, MIN_REDUCTION,
} from '../utils/carbonPlanner'

// Literal class names so Tailwind keeps them; hues match the footprint bar
const STYLE = {
  flights: { dot: 'bg-sky-500', accent: 'accent-sky-500' },
  stays: { dot: 'bg-purple-500', accent: 'accent-purple-500' },
  ground: { dot: 'bg-amber-500', accent: 'accent-amber-500' },
  activities: { dot: 'bg-pink-500', accent: 'accent-pink-500' },
  food: { dot: 'bg-green-500', accent: 'accent-green-500' },
}
const ANNOUNCE_DELAY_MS = 500

const kg0 = (n) => fmtNumber(Math.round(n))
// Sliders run 0..STEPS over [floor, current] so both ends are always exact
// (a kg step would leave the current estimate unreachable on most ranges)
const STEPS = 100
const toStep = (kg, lo, hi) => (hi > lo ? Math.round(((kg - lo) / (hi - lo)) * STEPS) : STEPS)
const fromStep = (v, lo, hi) => lo + (Number(v) / STEPS) * (hi - lo)
const pct = (current, target) => (current > 0
  ? fmtNumber((target - current) / current, { style: 'percent', maximumFractionDigits: 0, signDisplay: 'exceptZero' })
  : fmtNumber(0, { style: 'percent' }))

/**
 * Carbon planner (#8): one slider per footprint category plus a whole-trip
 * slider, each between a realistic floor and today's estimate, with the live
 * change and what it equals. "Re-plan trip" hands the C1 patch
 * (`carbon_target_kg`, `carbon_targets`, `carbon_appetite`) to `onReplan`.
 * `data` is the POST /api/carbon/trip answer; `baseAppetite` the search's
 * current `carbon_appetite` (a re-plan never raises it).
 */
export default function CarbonPlanner({ data, baseAppetite, onReplan, onPendingChange }) {
  const { t } = useTranslation('results')
  const cats = useMemo(() => plannerCategories(data), [data])
  const [pos, setPos] = useState({})
  const [announced, setAnnounced] = useState('')
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])
  // Item 4: report the current carbon-planner patch to the page so any Re-plan
  // button (not just this one) re-plans with these targets.
  useEffect(() => {
    if (onPendingChange && cats.length) {
      onPendingChange(replanPatch(cats, pos, { base: baseAppetite }))
    }
  }, [onPendingChange, cats, pos, baseAppetite])

  if (!cats.length) return null

  const targets = targetsFor(cats, pos)
  const current = sumOf(cats, 'current')
  const floor = sumOf(cats, 'min')
  const target = cats.reduce((s, c) => s + targets[c.key], 0)
  const reduction = reductionOf(current, target)
  const changed = reduction >= MIN_REDUCTION
  const saved = Math.max(0, current - target)
  // The dial follows the sliders. The answer's `suggested_appetite` belongs to
  // the target the request carried (the previous re-plan's), not to these.
  const patch = replanPatch(cats, pos, { base: baseAppetite })
  const catName = (key) => t(`carbon.cat.${key}`)
  const cmp = data?.comparisons || {}
  const totalKg = Number(data?.total_kg) || current
  // Equivalences scale linearly with kg (car km = kg ÷ the car factor)
  const savedCarKm = cmp.car_km > 0 && totalKg > 0 ? Math.round((cmp.car_km * saved) / totalKg) : 0
  const budgetShare = cmp.budget_share > 0 && totalKg > 0 ? (cmp.budget_share * target) / totalKg : 0

  const announceLater = (msg) => {
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setAnnounced(msg), ANNOUNCE_DELAY_MS)
  }
  const setCategory = (c, kg) => {
    setPos((p) => ({ ...p, [c.key]: positionFor(c, kg) }))
    announceLater(t('carbonPlanner.announce', { name: catName(c.key), kg: kg0(kg), delta: pct(c.current, kg) }))
  }
  const setTotal = (kg) => {
    setPos((p) => positionsForTotal(cats, p, kg))
    announceLater(t('carbonPlanner.announce', { name: t('carbonPlanner.total'), kg: kg0(kg), delta: pct(current, kg) }))
  }
  const reset = () => {
    clearTimeout(timer.current)
    setPos({})
    setAnnounced(t('carbonPlanner.resetDone'))
  }

  const totalSpan = current - floor
  return (
    <div data-testid="carbon-planner" className="mt-4 rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50 via-white to-teal-50 p-3 sm:p-4">
      <div className="flex items-start gap-2">
        <span className="w-7 h-7 shrink-0 rounded-lg bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center" aria-hidden="true">
          <Target size={14} className="text-white" />
        </span>
        <div className="min-w-0 flex-1">
          <h4 className="text-sm font-bold text-gray-800">{t('carbonPlanner.title')}</h4>
          <p className="text-xs text-gray-500">{t('carbonPlanner.subtitle')}</p>
        </div>
        <button type="button" data-tid="carbon.planner-reset" onClick={reset} disabled={!changed && !Object.keys(pos).length}
          className="shrink-0 flex items-center gap-1 px-2.5 py-1 min-h-[32px] rounded-full text-xs font-semibold border bg-white text-gray-600 border-gray-200 hover:bg-gray-50 disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500">
          <RotateCcw size={11} aria-hidden="true" /> {t('carbonPlanner.reset')}
        </button>
      </div>

      {/* Whole trip */}
      <div className="mt-3 rounded-xl bg-white/80 border border-emerald-100 p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <label htmlFor="carbon-planner-total" className="text-xs font-semibold text-gray-700">{t('carbonPlanner.total')}</label>
          <span className="flex items-baseline gap-2">
            <span data-testid="carbon-planner-total" className="text-lg font-bold text-gray-900 tabular-nums">{t('carbon.kg', { kg: kg0(target) })}</span>
            <span data-testid="carbon-planner-delta"
              className={`text-xs font-semibold tabular-nums px-1.5 py-0.5 rounded-full ${changed ? 'bg-emerald-100 text-emerald-800' : 'bg-gray-100 text-gray-500'}`}>
              {changed ? t('carbonPlanner.delta', { pct: pct(current, target) }) : t('carbonPlanner.atCurrent')}
            </span>
          </span>
        </div>
        <input id="carbon-planner-total" data-tid="carbon.planner-total" data-key="total" type="range"
          min="0" max={STEPS} step="1" value={toStep(target, floor, current)} disabled={totalSpan <= 0}
          aria-valuetext={t('carbonPlanner.valueText', { name: t('carbonPlanner.total'), kg: kg0(target), delta: pct(current, target) })}
          onChange={(e) => setTotal(fromStep(e.target.value, floor, current))}
          className="w-full mt-2 h-6 cursor-pointer accent-emerald-600 disabled:cursor-not-allowed" />
        <div className="flex justify-between text-[11px] text-gray-400 tabular-nums">
          <span>{t('carbonPlanner.floor', { kg: kg0(floor) })}</span>
          <span>{t('carbonPlanner.now', { kg: kg0(current) })}</span>
        </div>
        {(saved >= 1 || budgetShare > 0) && (
          <ul className="mt-2 space-y-0.5 text-xs text-emerald-800">
            {saved >= 1 && (
              <li data-testid="carbon-planner-saves" className="flex items-start gap-1.5">
                <Sparkles size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>{savedCarKm > 0
                  ? t('carbonPlanner.savesCar', { kg: kg0(saved), km: fmtNumber(savedCarKm) })
                  : t('carbonPlanner.saves', { kg: kg0(saved) })}</span>
              </li>
            )}
            {budgetShare > 0 && changed && (
              <li className="pl-[18px] text-gray-600">
                {t('carbon.budget', { pct: fmtNumber(budgetShare, { style: 'percent', maximumFractionDigits: 0 }), tonnes: fmtNumber((cmp.annual_budget_kg || 2000) / 1000) })}
              </li>
            )}
          </ul>
        )}
      </div>

      {/* Per category */}
      <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
        {cats.map((c) => {
          const id = `carbon-planner-${c.key}`
          const kg = targets[c.key]
          const span = c.current - c.min
          const moved = reductionOf(c.current, kg) >= MIN_REDUCTION
          return (
            <div key={c.key} className="min-w-0 rounded-xl bg-white/70 border border-gray-100 p-2.5">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor={id} className="flex items-center gap-1.5 text-xs font-semibold text-gray-700 min-w-0">
                  <span className={`w-2 h-2 shrink-0 rounded-full ${STYLE[c.key].dot}`} aria-hidden="true" />
                  <span className="truncate">{catName(c.key)}</span>
                </label>
                <span className="text-sm font-bold text-gray-900 tabular-nums" data-testid={`carbon-planner-value-${c.key}`}>
                  {t('carbon.kg', { kg: kg0(kg) })}
                </span>
              </div>
              <input id={id} data-key={c.key} data-tid={`carbon.planner-slider-${c.key}`} type="range"
                min="0" max={STEPS} step="1" value={toStep(kg, c.min, c.current)} disabled={span <= 0}
                aria-valuetext={t('carbonPlanner.valueText', { name: catName(c.key), kg: kg0(kg), delta: pct(c.current, kg) })}
                onChange={(e) => setCategory(c, fromStep(e.target.value, c.min, c.current))}
                className={`w-full mt-1 h-6 cursor-pointer disabled:cursor-not-allowed ${STYLE[c.key].accent}`} />
              <p className="flex justify-between gap-2 text-[11px] text-gray-500 tabular-nums">
                <span>{t('carbonPlanner.range', { min: kg0(c.min), max: kg0(c.current) })}</span>
                <span className={moved ? 'font-semibold text-emerald-700' : 'text-gray-400'}>
                  {moved ? t('carbonPlanner.delta', { pct: pct(c.current, kg) }) : t('carbonPlanner.atCurrent')}
                </span>
              </p>
              {c.noteCode && (
                <p data-testid={`carbon-planner-note-${c.key}`} className="mt-1 text-[11px] text-gray-500">
                  {t(`carbonPlanner.note.${c.noteCode}`, { defaultValue: '' })}
                </p>
              )}
              {c.levers.length > 0 && (
                <div className="mt-1.5" data-testid={`carbon-planner-levers-${c.key}`}>
                  <p className="text-[11px] font-semibold text-emerald-800">{t('carbonPlanner.howTo')}</p>
                  <ul className="mt-0.5 space-y-0.5">
                    {c.levers.slice(0, 3).map((l, i) => (
                      <li key={l.code || i} className="flex items-start gap-1 text-[11px] text-gray-600">
                        <span aria-hidden="true" className="text-emerald-600">•</span>
                        <span className="flex-1 min-w-0">{leverName(l, t)}</span>
                        {l.saving_kg > 0 && (
                          <span className="shrink-0 tabular-nums text-emerald-700 font-medium">{t('carbonPlanner.leverSaving', { kg: kg0(l.saving_kg) })}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )
        })}
      </div>

      {onReplan && (
        <div className="mt-3 flex flex-col-reverse sm:flex-row sm:items-center gap-2">
          <p className="text-[11px] text-gray-500 flex-1" data-testid="carbon-planner-hint">
            {changed
              ? t('carbonPlanner.replanHint', { band: t(`carbonPlanner.band.${appetiteBand(patch.carbon_appetite)}`) })
              : t('carbonPlanner.noChange')}
          </p>
          <button type="button" data-tid="carbon.planner-replan" disabled={!changed}
            onClick={() => onReplan(patch)}
            className="w-full sm:w-auto flex items-center justify-center gap-1.5 px-4 py-2 min-h-[40px] rounded-full text-sm font-semibold bg-emerald-700 text-white shadow-sm hover:bg-emerald-800 disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 focus-visible:ring-emerald-500 transition-colors">
            <RefreshCw size={14} aria-hidden="true" /> {t('carbonPlanner.replan')}
          </button>
        </div>
      )}
      <p className="mt-2 text-[11px] text-gray-400">{t('carbonPlanner.estimateNote')}</p>
      <p aria-live="polite" className="sr-only">{announced}</p>
    </div>
  )
}
