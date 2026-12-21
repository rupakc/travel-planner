// Weather forecast section of the Results page: one full-width row per day,
// columns aligned across every day (day · icon · conditions · temperature
// range · rain · wind). Mobile-first: on narrow phones each row folds into two
// lines (day / icon / temperatures, then conditions + rain + wind) with no
// horizontal scroll; from `sm` up it is a single aligned grid row with a
// column header. Colours come from the theme tokens, so dark mode is automatic.
import { useTranslation } from 'react-i18next'
import { AlertTriangle, CalendarDays, Droplets, Wind } from 'lucide-react'
import { fmtDate, fmtNumber } from '../../i18n/format'

const WMO_EMOJI = {
  0: '☀️', 1: '🌤️', 2: '⛅', 3: '☁️',
  45: '🌫️', 48: '🌫️',
  51: '🌦️', 53: '🌧️', 55: '🌧️',
  61: '🌧️', 63: '🌧️', 65: '🌧️',
  71: '🌨️', 73: '❄️', 75: '❄️', 77: '❄️',
  80: '🌦️', 81: '🌧️', 82: '⛈️',
  85: '🌨️', 86: '❄️',
  95: '⛈️', 96: '⛈️', 99: '⛈️',
}

// Finite number or null — the backend may send strings, nulls or nothing.
export const num = (v) => {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

// One template shared by every row (and the header) so the columns line up
// across all days. Mobile: 3 columns over 2 lines; sm+: 6 columns, 1 line.
const ROW_GRID = [
  'items-center gap-x-3 gap-y-1',
  "grid-cols-[minmax(0,1fr)_2rem_minmax(0,7.5rem)] min-[400px]:grid-cols-[minmax(0,1fr)_2rem_minmax(0,8.5rem)] [grid-template-areas:'day_icon_temp'_'meta_meta_meta']",
  "sm:grid-cols-[minmax(5.5rem,1fr)_2.25rem_minmax(0,1.6fr)_minmax(0,2.2fr)_minmax(4.25rem,0.8fr)_minmax(4.75rem,0.8fr)] sm:[grid-template-areas:'day_icon_cond_temp_rain_wind'] sm:gap-y-0",
].join(' ')

// Overall low/high of the whole forecast, so every day's range bar shares one
// scale and the bars can be compared at a glance.
export function tempScale(days) {
  let lo = Infinity
  let hi = -Infinity
  for (const d of days || []) {
    for (const v of [num(d?.temp_low_c), num(d?.temp_high_c)]) {
      if (v == null) continue
      if (v < lo) lo = v
      if (v > hi) hi = v
    }
  }
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null
  return { lo, hi: hi === lo ? lo + 1 : hi }
}

function TempRange({ low, high, scale }) {
  const { t } = useTranslation('results')
  const deg = (v) => (v == null ? '—' : `${Math.round(v)}°`)
  const a = low ?? high
  const b = high ?? low
  let bar = null
  if (scale && a != null && b != null) {
    const span = scale.hi - scale.lo
    const left = Math.max(0, Math.min(96, ((Math.min(a, b) - scale.lo) / span) * 100))
    const width = Math.max(4, Math.min(100 - left, ((Math.abs(b - a)) / span) * 100))
    bar = (
      <span aria-hidden="true" data-testid="weather-range" className="relative h-1.5 flex-1 min-w-[1.5rem] rounded-full bg-slate-100">
        <span className="absolute inset-y-0 rounded-full bg-gradient-to-r from-sky-400 to-amber-400"
          style={{ left: `${left}%`, width: `${width}%` }} />
      </span>
    )
  }
  return (
    <span className="flex items-center gap-2 w-full text-sm tabular-nums" title={t('weatherForecast.tempUnit')}>
      <span className="w-8 shrink-0 text-right text-slate-400">{deg(low)}</span>
      {bar || <span aria-hidden="true" className="flex-1" />}
      <span className="w-8 shrink-0 font-semibold text-slate-800">{deg(high)}</span>
    </span>
  )
}

function WeatherDayRow({ day, scale }) {
  const { t } = useTranslation('results')
  const date = typeof day?.date === 'string' && day.date ? new Date(`${day.date}T00:00:00`) : null
  const weekday = date ? fmtDate(date, { weekday: 'short' }) : ''
  const dayMonth = date ? fmtDate(date, { month: 'short', day: 'numeric' }) : ''
  const emoji = WMO_EMOJI[num(day?.weather_code)] ?? '🌡️'
  const description = typeof day?.description === 'string' ? day.description : ''
  const high = num(day?.temp_high_c)
  const low = num(day?.temp_low_c)
  const precip = num(day?.precipitation_mm)
  // Rain chance is optional (Open-Meteo daily sums carry none); shown only when sent.
  const chance = num(day?.precipitation_probability ?? day?.rain_chance_pct)
  const wind = num(day?.wind_kmh)
  const poor = !!day?.is_poor

  const precipText = precip == null ? '—' : t('weatherForecast.rainMm', { mm: fmtNumber(precip, { maximumFractionDigits: 1 }) })
  const windText = wind == null ? '—' : t('weatherForecast.windKmh', { kmh: fmtNumber(Math.round(wind)) })
  const summary = [
    [weekday, dayMonth].filter(Boolean).join(' ') || t('weatherForecast.unknownDay'),
    description,
    high != null ? t('weatherForecast.srHigh', { deg: Math.round(high) }) : null,
    low != null ? t('weatherForecast.srLow', { deg: Math.round(low) }) : null,
    precip != null ? t('weatherForecast.srRain', { amount: precipText }) : null,
    chance != null ? t('weatherForecast.srChance', { pct: Math.round(chance) }) : null,
    wind != null ? t('weatherForecast.srWind', { speed: windText }) : null,
    poor ? t('weatherForecast.poorDay') : null,
  ].filter(Boolean).join(', ')

  return (
    <li aria-label={summary} data-testid="weather-day"
      className={`grid ${ROW_GRID} w-full min-h-[3.5rem] sm:min-h-[4rem] rounded-xl border px-3 py-2.5 transition-colors ${poor ? 'border-amber-200 bg-amber-50/70' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
      <div className="[grid-area:day] min-w-0 flex flex-col items-start min-[400px]:flex-row min-[400px]:items-baseline min-[400px]:gap-1.5 sm:flex-col sm:items-start sm:gap-0">
        <span className="inline-flex items-center gap-1 min-w-0 text-sm font-semibold text-slate-800 capitalize">
          <span className="truncate">{weekday || '—'}</span>
          {poor && (
            <span title={t('weatherForecast.poorDay')} className="inline-flex shrink-0" data-testid="weather-poor">
              <AlertTriangle size={12} aria-hidden="true" className="text-amber-500" />
            </span>
          )}
        </span>
        <span className="text-xs text-slate-500 truncate">{dayMonth}</span>
      </div>
      <span aria-hidden="true" className="[grid-area:icon] justify-self-center text-2xl leading-none">{emoji}</span>
      <div className="[grid-area:temp] min-w-0">
        <TempRange low={low} high={high} scale={scale} />
      </div>
      {/* Mobile: one wrapped line under the row; sm+: dissolves into the grid. */}
      <div className="[grid-area:meta] min-w-0 flex items-center gap-x-3 gap-y-0.5 flex-wrap sm:contents">
        <span className="sm:[grid-area:cond] min-w-0 flex-1 truncate text-xs text-slate-600 leading-snug sm:whitespace-normal sm:line-clamp-2 sm:text-sm" title={description || undefined}>
          {description || '—'}
        </span>
        <span className={`sm:[grid-area:rain] shrink-0 inline-flex items-center gap-1 text-xs tabular-nums sm:justify-self-center ${precip ? 'text-sky-700' : 'text-slate-400'}`}>
          <Droplets size={12} aria-hidden="true" className="shrink-0" />
          <span>{precipText}</span>
          {chance != null && <span className="text-slate-400">· {Math.round(chance)}%</span>}
        </span>
        <span className="sm:[grid-area:wind] shrink-0 inline-flex items-center gap-1 text-xs tabular-nums text-slate-500 sm:justify-self-center">
          <Wind size={12} aria-hidden="true" className="shrink-0" />
          <span>{windText}</span>
        </span>
      </div>
    </li>
  )
}

// Column headings, sm+ only (on phones every value carries its own icon).
function ForecastHeader() {
  const { t } = useTranslation('results')
  return (
    <div aria-hidden="true" className={`${ROW_GRID} hidden sm:grid px-3 text-[11px] font-semibold uppercase tracking-wide text-slate-400`}>
      <span className="[grid-area:day]">{t('weatherForecast.colDay')}</span>
      <span className="[grid-area:cond]">{t('weatherForecast.colConditions')}</span>
      <span className="[grid-area:temp] flex justify-between px-1"><span>{t('weatherForecast.colLow')}</span><span>{t('weatherForecast.colHigh')}</span></span>
      <span className="[grid-area:rain] justify-self-center">{t('weatherForecast.colRain')}</span>
      <span className="[grid-area:wind] justify-self-center">{t('weatherForecast.colWind')}</span>
    </div>
  )
}

export function WeatherDayList({ days, scale, label }) {
  if (!days?.length) return null
  return (
    <div className="w-full space-y-1.5">
      <ForecastHeader />
      <ul role="list" aria-label={label} className="w-full space-y-1.5">
        {days.map((day, i) => <WeatherDayRow key={`${day?.city || ''}-${day?.date || i}-${i}`} day={day} scale={scale} />)}
      </ul>
    </div>
  )
}

// Kept for callers/tests that import the per-day renderer by its old name.
export function WeatherDayCard({ day }) {
  return <ul role="list" className="w-full"><WeatherDayRow day={day} scale={tempScale([day])} /></ul>
}

// Soft, theme-consistent "when to go" advice for a destination.
// Feature-detected: renders nothing unless the backend sent an advice object.
export function WeatherAdvice({ advice }) {
  const { t } = useTranslation('results')
  if (!advice || typeof advice !== 'object') return null
  const rows = [
    ['seasonal', advice.seasonal],
    ['adjacent', advice.adjacent],
    ['best_time', advice.best_time],
  ].filter(([, v]) => typeof v === 'string' && v.trim())
  if (!rows.length) return null
  const labelKey = { seasonal: 'weather.advice.seasonal', adjacent: 'weather.advice.adjacent', best_time: 'weather.advice.bestTime' }
  return (
    <div className="rounded-xl border border-sky-100 bg-gradient-to-br from-sky-50 to-indigo-50 px-3 py-2.5">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-sky-800 mb-1.5">
        <CalendarDays size={13} aria-hidden="true" /> {t('weather.advice.title')}
      </p>
      <dl className="grid gap-2 sm:grid-cols-3">
        {rows.map(([key, value]) => (
          <div key={key}>
            <dt className="text-[11px] font-semibold uppercase tracking-wide text-indigo-500/90">{t(labelKey[key])}</dt>
            <dd className="text-xs text-gray-600 leading-snug mt-0.5">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

// First-segment, lower-cased city key so "Paris, France" (advice_by_city key)
// matches the "Paris" group label.
const cityAdviceKey = (c) => String(c || '').split(',')[0].trim().toLowerCase()

export function WeatherSection({ data }) {
  const { t } = useTranslation('results')
  const allDays = Array.isArray(data?.days) ? data.days.filter(d => d && typeof d === 'object') : []
  if (!allDays.length) return null
  const poor = num(data.poor_weather_day_count) ?? 0
  const isEstimate = String(data.source || '').includes('llm-estimate')
  // One shared temperature scale for the whole trip, so bars compare across stops.
  const scale = tempScale(allDays)
  // Group consecutive days by city (multi-city trips) so each stop gets a
  // clearly-labelled block in journey order; single-city trips stay one list.
  const groups = []
  for (const day of allDays) {
    const city = String(day.city || '').split(',')[0].trim()
    const last = groups[groups.length - 1]
    if (last && last.city === city) last.days.push(day)
    else groups.push({ city, days: [day] })
  }
  const multiCity = groups.filter(g => g.city).length > 1
  // advice_by_city is keyed by the full destination name; index by first segment.
  const adviceByCity = {}
  if (data.advice_by_city && typeof data.advice_by_city === 'object') {
    for (const [name, adv] of Object.entries(data.advice_by_city)) adviceByCity[cityAdviceKey(name)] = adv
  }
  return (
    <div className="w-full p-3 sm:p-4 space-y-3" data-testid="weather-forecast">
      {isEstimate && (
        <p className="text-xs text-gray-500 italic">{t('weather.estimate')}</p>
      )}
      {multiCity ? (
        groups.map((g, gi) => (
          <section key={`${g.city}-${gi}`} className="w-full space-y-1.5" aria-label={g.city || t('weather.enRoute')}>
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold">📍 {g.city || t('weather.enRoute')}</span>
              <span className="text-[11px] text-gray-400">
                {t('weather.days', { count: g.days.length })}
              </span>
            </div>
            <WeatherDayList days={g.days} scale={scale} label={t('weatherForecast.listLabelCity', { city: g.city || t('weather.enRoute') })} />
            <WeatherAdvice advice={adviceByCity[cityAdviceKey(g.city)]} />
          </section>
        ))
      ) : (
        <>
          <WeatherDayList days={allDays} scale={scale} label={t('weatherForecast.listLabel')} />
          <WeatherAdvice advice={data.advice} />
        </>
      )}
      {poor > 0 && (
        <div className="flex items-center gap-2 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 text-sm text-amber-700">
          <AlertTriangle size={14} className="shrink-0" aria-hidden="true" />
          <span>{t('weather.poorDays', { count: poor })}</span>
        </div>
      )}
    </div>
  )
}

export default WeatherSection
