import { useMemo, useState } from 'react'
import { ChevronDown, Info, Plus, Check, Undo2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { fmtDate, fmtNumber } from '../i18n/format'
import { scheduleDays, timeRange } from '../utils/schedule'
import { useCoPilot } from '../context/CoPilotContext'
import { withoutPlaceholderCosts } from '../utils/itineraryLayout'
import { dailyCarbonKg, dailyCarbonBasis, fmtCarbonKg } from '../utils/dailyCarbon'
import {
  allSlots as allPlanSlotsOf, daySlots as dayPlanSlotsOf, planSlotFromSlot, slotKeyOf, allAdded,
} from '../utils/itineraryPlan'

const usd = (n) => fmtNumber(n, { style: 'currency', currency: 'USD', minimumFractionDigits: 0, maximumFractionDigits: 2 })

const TIME_COLS = [
  { key: 'morning',   label: 'Morning',   icon: '🌅', border: 'border-sky-400',    bg: 'bg-sky-50',    text: 'text-sky-700',    dot: 'bg-sky-400' },
  { key: 'afternoon', label: 'Afternoon', icon: '☀️',  border: 'border-teal-400',   bg: 'bg-teal-50',   text: 'text-teal-700',   dot: 'bg-teal-400' },
  { key: 'evening',   label: 'Evening',   icon: '🌙', border: 'border-indigo-400', bg: 'bg-indigo-50', text: 'text-indigo-700', dot: 'bg-indigo-400' },
]

const WMO_EMOJI = {
  0: '☀️', 1: '🌤️', 2: '⛅', 3: '☁️',
  45: '🌫️', 48: '🌫️',
  51: '🌦️', 53: '🌧️', 55: '🌧️',
  61: '🌧️', 63: '🌧️', 65: '🌧️',
  71: '🌨️', 73: '🌨️', 75: '❄️', 77: '❄️',
  80: '🌦️', 81: '🌧️', 82: '⛈️',
  85: '🌨️', 86: '❄️',
  95: '⛈️', 96: '⛈️', 99: '⛈️',
}

function normalizeTimeOfDay(str) {
  if (!str) return 'other'
  const s = str.toLowerCase()
  if (s.includes('morning')) return 'morning'
  if (s.includes('afternoon')) return 'afternoon'
  if (s.includes('evening') || s.includes('night')) return 'evening'
  return 'other'
}

function ActivityCard({ slot, col, dayNumber, onAddSlot, inPlan = false, edits }) {
  const { t } = useTranslation('itinerary')
  const askCoPilot = useCoPilot()
  // Details ("more") are shown by default; the user can collapse them.
  const [expanded, setExpanded] = useState(true)
  const hasDetails = slot.notes || slot.duration_hours || slot.estimated_cost_usd != null
  const range = timeRange(slot)

  return (
    <div
      onClick={() => hasDetails && setExpanded(e => !e)}
      className={`border-l-4 ${col.border} ${col.bg} rounded-r-lg p-2.5 transition-all ${hasDetails ? 'cursor-pointer hover:brightness-95' : ''}`}
    >
      {range && <p data-slot-time className="text-[11px] font-medium text-gray-500 tabular-nums">{range}</p>}
      <p className={`text-sm font-semibold ${col.text} leading-snug line-clamp-2`} title={slot.activity}>
        {slot.activity}
      </p>
      {slot.location && (
        <p className="text-xs text-gray-500 mt-0.5 flex items-center gap-0.5">
          <span>📍</span>{slot.location}
        </p>
      )}
      {!expanded && (slot.duration_hours || slot.estimated_cost_usd != null) && (
        <p className="text-xs text-gray-400 mt-1">
          {slot.duration_hours ? `⏱ ${t('timeline.durationShort', { hours: slot.duration_hours })}` : ''}
          {slot.duration_hours && slot.estimated_cost_usd != null ? ' · ' : ''}
          {slot.estimated_cost_usd != null ? usd(slot.estimated_cost_usd) : ''}
        </p>
      )}
      {expanded && (
        <div className="mt-1.5 pt-1.5 border-t border-current/10 space-y-0.5">
          {slot.duration_hours && (
            <p className="text-xs text-gray-600">⏱ {t('timeline.durationLong', { count: slot.duration_hours })}</p>
          )}
          {slot.estimated_cost_usd != null && (
            <p className="text-xs text-gray-600">💰 {t('cost.est', { cost: usd(slot.estimated_cost_usd) })}</p>
          )}
          {slot.notes && (
            <p className="text-xs text-gray-500 italic">{slot.notes}</p>
          )}
        </div>
      )}
      {hasDetails && (
        <p className={`text-[11px] ${col.text} opacity-50 mt-1`}>{expanded ? t('timeline.less') : t('timeline.more')}</p>
      )}
      {onAddSlot && slot.activity && (
        <div className="mt-1.5" onClick={(e) => e.stopPropagation()}>
          <button type="button" data-tid="itinerary.plan"
            aria-label={inPlan ? t('aria.removeFromPlan', { name: slot.activity }) : t('aria.addToPlan', { name: slot.activity })}
            onClick={() => onAddSlot(planSlotFromSlot(slot, dayNumber, edits))}
            className={`relative inline-flex items-center gap-1 rounded-full leading-none px-3 py-1.5 text-[11px] font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 after:absolute after:inset-x-0 after:top-1/2 after:h-11 after:-translate-y-1/2 after:content-[''] ${
              inPlan ? 'bg-teal-700 text-white' : 'border border-teal-200 bg-white/70 text-teal-700 hover:bg-teal-50'
            }`}>
            {inPlan ? <><Check size={11} /> {t('action.inPlan')}</> : <><Plus size={11} /> {t('action.plan')}</>}
          </button>
        </div>
      )}
      {askCoPilot && slot.activity && (
        <div className="mt-1.5 flex flex-wrap gap-1" onClick={(e) => e.stopPropagation()}>
          <button type="button" data-tid="workspace.copilot.slot-swap"
            onClick={() => askCoPilot(t('timeline.copilot.askSwap', { activity: slot.activity }), { intent: 'itinerary_qa' })}
            className="rounded-full border border-teal-200 bg-white/70 px-2 py-0.5 text-[11px] font-medium text-teal-700 hover:bg-teal-50">
            {t('timeline.copilot.swap')}
          </button>
          <button type="button" data-tid="workspace.copilot.slot-why"
            onClick={() => askCoPilot(t('timeline.copilot.askWhy', { activity: slot.activity }), { intent: 'itinerary_qa' })}
            className="rounded-full border border-teal-200 bg-white/70 px-2 py-0.5 text-[11px] font-medium text-teal-700 hover:bg-teal-50">
            {t('timeline.copilot.why')}
          </button>
        </div>
      )}
    </div>
  )
}

function EmptySlot() {
  return (
    <div className="border border-dashed border-gray-200 rounded-lg p-2.5 min-h-[64px] flex items-center justify-center">
      <span className="text-xs text-gray-300">—</span>
    </div>
  )
}

/**
 * "Est. daily carbon footprint ~N kg CO₂e" (#12), styled like the daily spend
 * row: label + value + a bar (scaled to the trip's heaviest day), an
 * "Estimate" tag and a toggle with how it was worked out (`carbon.basis`).
 */
function DailyCarbon({ dayData, maxKg }) {
  const { t } = useTranslation('itinerary')
  const [showBasis, setShowBasis] = useState(false)
  const kg = dailyCarbonKg(dayData)
  if (kg == null) return null
  const basis = dailyCarbonBasis(dayData) || t('dailyCarbon.basisFallback')
  const basisId = `daily-carbon-basis-${dayData.day_number ?? dayData.date}`
  return (
    <div data-testid="daily-carbon" className="px-3 pb-3">
      <div className="flex items-center justify-between gap-2 text-xs text-gray-400 mb-1">
        <span className="flex flex-wrap items-center gap-1 min-w-0">
          <span>{t('dailyCarbon.label')}</span>
          <span className="shrink-0 px-1 rounded border border-amber-200 bg-amber-50 text-amber-700 text-[10px] font-medium">{t('dailyCarbon.estimate')}</span>
          <button type="button" data-tid="timeline.daily-carbon-basis" aria-expanded={showBasis} aria-controls={basisId}
            aria-label={t('dailyCarbon.basis')} title={basis}
            onClick={() => setShowBasis((v) => !v)}
            className="shrink-0 p-1 -m-1 rounded-full text-gray-400 hover:text-emerald-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500">
            <Info size={12} aria-hidden="true" />
          </button>
        </span>
        <span data-testid="daily-carbon-value" className="font-medium text-gray-600 tabular-nums shrink-0">{t('dailyCarbon.value', { kg: fmtCarbonKg(kg) })}</span>
      </div>
      <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-emerald-400 to-emerald-500 rounded-full transition-all"
          style={{ width: `${maxKg > 0 ? Math.min(100, (kg / maxKg) * 100) : 0}%` }}
        />
      </div>
      {showBasis && <p id={basisId} className="mt-1 text-[11px] text-gray-500">{basis}</p>}
    </div>
  )
}

function DayCard({ dayData, weatherDay, maxCarbonKg, dayIndex, onAddDay, onAddSlot, selectedKeys, edits }) {
  const { t } = useTranslation('itinerary')
  const [collapsed, setCollapsed] = useState(false)
  const wCode = weatherDay?.weather_code
  const dayPlanSlots = (onAddDay || onAddSlot) ? dayPlanSlotsOf(dayData, edits) : []
  const dayAdded = !!onAddDay && allAdded(dayPlanSlots, selectedKeys)

  const byTime = useMemo(() => {
    const m = { morning: null, afternoon: null, evening: null }
    for (const slot of (dayData.slots || [])) {
      const key = normalizeTimeOfDay(slot.time_of_day)
      if (key in m && !m[key]) m[key] = slot
    }
    return m
  }, [dayData.slots])

  const dateLabel = fmtDate(dayData.date + 'T12:00:00', {
    weekday: 'long', month: 'short', day: 'numeric',
  })

  return (
    <div className="rounded-2xl overflow-hidden border border-teal-100 bg-surface shadow-sm">
      {/* Day header — soft, theme-consistent teal→cyan gradient (both modes) */}
      <button
        type="button"
        data-tid="timeline.day-toggle"
        onClick={() => setCollapsed(c => !c)}
        className="w-full bg-gradient-to-r from-teal-600 to-cyan-700 text-white px-4 py-3 flex items-center justify-between gap-2 hover:brightness-110 transition-all"
      >
        <div className="flex items-center gap-3 min-w-0">
          <span className="bg-white/20 text-white text-xs font-bold w-7 h-7 rounded-full flex items-center justify-center shrink-0">
            {dayData.day_number}
          </span>
          <div className="text-left min-w-0">
            <p className="text-sm font-semibold truncate">{dateLabel}</p>
            {dayData.theme && (
              <p className="text-xs text-white/80 truncate">{dayData.theme}</p>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {weatherDay && (
            <span className="text-xs text-white/95 flex items-center gap-1 bg-white/15 rounded-full px-2 py-0.5">
              {WMO_EMOJI[wCode] || '🌡️'} {Math.round(weatherDay.temp_high_c ?? 0)}°/{Math.round(weatherDay.temp_low_c ?? 0)}°C
            </span>
          )}
          <ChevronDown
            size={16}
            className={`text-white/80 transition-transform duration-300 ${collapsed ? '-rotate-90' : ''}`}
          />
        </div>
      </button>

      {/* Content */}
      {!collapsed && (
        <div className="bg-surface">
          {/* Add this whole day to My Plan */}
          {onAddDay && dayPlanSlots.length > 0 && (
            <div className="flex justify-end px-3 pt-3">
              <button type="button" data-tid="itinerary.addDay" disabled={dayAdded}
                aria-label={t('aria.addDay', { day: dayData.day_number })}
                onClick={() => onAddDay(dayIndex, dayPlanSlots)}
                className={`relative inline-flex items-center gap-1.5 rounded-full border leading-none px-3.5 py-2 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 after:absolute after:inset-x-0 after:top-1/2 after:h-11 after:-translate-y-1/2 after:content-[''] ${
                  dayAdded ? 'cursor-not-allowed border-gray-200 bg-gray-50 text-gray-400' : 'border-teal-200 bg-white text-teal-700 hover:bg-teal-50'
                }`}>
                {dayAdded ? <><Check size={12} /> {t('added')}</> : <><Plus size={12} /> {t('addDay')}</>}
              </button>
            </div>
          )}
          {/* Column headers — gentle per-period tint with an accent underline */}
          <div className="grid grid-cols-3">
            {TIME_COLS.map(col => (
              <div key={col.key} className={`px-2 py-2 text-center ${col.bg} border-b-2 ${col.border}`}>
                <span className={`text-xs font-semibold ${col.text}`}>{col.icon} {t(`time.${col.key}`)}</span>
              </div>
            ))}
          </div>

          {/* Activity slots */}
          <div className="grid grid-cols-3 gap-2 p-3">
            {TIME_COLS.map(col => (
              <div key={col.key}>
                {byTime[col.key]
                  ? <ActivityCard slot={byTime[col.key]} col={col} dayNumber={dayData.day_number}
                      onAddSlot={onAddSlot} edits={edits}
                      inPlan={!!onAddSlot && selectedKeys?.has(slotKeyOf(byTime[col.key], dayData.day_number))} />
                  : <EmptySlot col={col} />}
              </div>
            ))}
          </div>

          {/* Budget bar */}
          {dayData.daily_estimated_cost_usd != null && (
            <div className="px-3 pb-3">
              <div className="flex items-center justify-between text-xs text-gray-400 mb-1">
                <span>{t('timeline.dailySpend')}</span>
                <span className="font-medium text-gray-600">{usd(dayData.daily_estimated_cost_usd)}</span>
              </div>
              <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-teal-400 to-teal-500 rounded-full transition-all"
                  style={{ width: `${Math.min(100, (dayData.daily_estimated_cost_usd / 300) * 100)}%` }}
                />
              </div>
            </div>
          )}

          <DailyCarbon dayData={dayData} maxKg={maxCarbonKg} />
        </div>
      )}
    </div>
  )
}

export default function TimelineView({
  itineraryData, weatherData,
  onAddItineraryAll, onAddItineraryDay, onAddItinerarySlot, onUndoItineraryAll,
  selectedSlotKeys, itineraryEdits,
}) {
  const { t } = useTranslation('itinerary')
  // A template plan's filler costs are taken out first: no card, day bar or
  // My Plan slot built here can then show one as a cost
  const days = useMemo(() => scheduleDays(withoutPlaceholderCosts(itineraryData)?.days), [itineraryData])
  const weatherDays = weatherData?.days || []

  const weatherMap = useMemo(() => {
    const m = new Map()
    for (const w of weatherDays) m.set(w.date, w)
    return m
  }, [weatherDays])

  const maxCarbonKg = useMemo(() => Math.max(0, ...days.map((d) => dailyCarbonKg(d) ?? 0)), [days])

  // Bulk-add controls are feature-detected: hidden unless a parent wires them.
  const selectedKeys = selectedSlotKeys instanceof Set ? selectedSlotKeys : new Set()
  const canAddAll = typeof onAddItineraryAll === 'function'
  const allPlanSlots = useMemo(
    () => (canAddAll ? allPlanSlotsOf(days, itineraryEdits) : []),
    [canAddAll, days, itineraryEdits],
  )
  const allInPlan = canAddAll && allAdded(allPlanSlots, selectedKeys)

  if (!days.length) return null

  return (
    <div className="space-y-3 pb-4">
      {canAddAll && allPlanSlots.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <button type="button" data-tid="itinerary.addAll" disabled={allInPlan}
            aria-label={t('aria.addAll')}
            onClick={() => onAddItineraryAll(allPlanSlots)}
            className={`relative inline-flex items-center gap-1.5 rounded-full border leading-none px-5 py-2.5 text-sm font-semibold transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-1 after:absolute after:inset-x-0 after:top-1/2 after:h-11 after:-translate-y-1/2 after:content-[''] ${
              allInPlan ? 'cursor-not-allowed border-gray-200 bg-gray-50 text-gray-400' : 'border-teal-600 bg-teal-700 text-white hover:bg-teal-800'
            }`}>
            {allInPlan ? <><Check size={14} /> {t('added')}</> : <><Plus size={14} /> {t('addAll')}</>}
          </button>
          {allInPlan && typeof onUndoItineraryAll === 'function' && (
            <button type="button" data-tid="itinerary.addAll-undo"
              onClick={() => onUndoItineraryAll()}
              className="relative inline-flex items-center gap-1.5 rounded-full border border-gray-200 bg-white leading-none px-5 py-2.5 text-sm font-semibold text-gray-700 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-1 after:absolute after:inset-x-0 after:top-1/2 after:h-11 after:-translate-y-1/2 after:content-['']">
              <Undo2 size={14} /> {t('toolbar.undo')}
            </button>
          )}
        </div>
      )}
      {days.map((day, i) => (
        <DayCard
          key={day.date || i}
          dayData={day}
          weatherDay={weatherMap.get(day.date)}
          maxCarbonKg={maxCarbonKg}
          dayIndex={i}
          onAddDay={onAddItineraryDay}
          onAddSlot={onAddItinerarySlot}
          selectedKeys={selectedKeys}
          edits={itineraryEdits}
        />
      ))}
    </div>
  )
}
