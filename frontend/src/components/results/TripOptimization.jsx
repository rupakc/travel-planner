import { useEffect, useId, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { budgetCheckSentence, localizeEngineFinding } from '../../utils/budgetCheck'
import {
  AlertCircle, AlertTriangle, Info, Loader2, RefreshCw, ShieldCheck, Sparkles, Wand2, CheckCircle2, ChevronDown,
} from 'lucide-react'
import { useClientConfig } from '../../hooks/useClientConfig'

// ─── Trip Optimization (Trip Health Check) ───────────────────────────────────
//
// Two shapes of `data` are supported, feature-detected:
//  - old backend: { overall, score, summary, findings: [{severity, category, issue, suggestion, day_number}] }
//    → read-only list of every finding, sorted by severity (unchanged display).
//  - new backend (CONTRACTS C7): `mitigated` is an array. High-risk findings were
//    already fixed by the itinerary agent and live in `mitigated`; `findings` are
//    medium/low (plus any high the loop could not fix, `unresolved: true`). The
//    user can pick findings and re-plan the trip with them (`onReplan`).
//  - review loop (`resolved` is a boolean; feature-detected, an older backend
//    sends none of this): the loop revises the plan until no high finding the
//    plan can fix is left. A high finding in `findings` is then one of two
//    things, and neither is drawn as a "high risk" card:
//      · `advisory: true`: nothing in the day plan fixes it (a visa deadline,
//        a storm season); a calm sentence with what to do, never selectable;
//      · otherwise an open issue the review could not fix: a plain sentence,
//        listed first, selectable for a re-plan.
//    `mitigated[].fix` is a rule-based change, said in the reader's language.

/** Most suggestions one re-plan can carry (request `optimizations` max 12). */
export const MAX_OPTIMIZATIONS = 12

const OVERALL_STYLES = {
  green: { ring: 'text-emerald-500', chip: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  amber: { ring: 'text-amber-500',   chip: 'bg-amber-50 text-amber-700 border-amber-200' },
  red:   { ring: 'text-red-500',     chip: 'bg-red-50 text-red-700 border-red-200' },
}

const SEVERITY_STYLES = {
  high:   { chip: 'bg-red-50 text-red-700 border-red-200',       icon: AlertCircle },
  medium: { chip: 'bg-amber-50 text-amber-700 border-amber-200', icon: AlertTriangle },
  low:    { chip: 'bg-sky-50 text-sky-700 border-sky-200',       icon: Info },
}

const SEVERITY_RANK = { high: 0, medium: 1, low: 2 }
const CATEGORY_EMOJI = { pacing: '🏃', timing: '⏰', visa: '🛂', weather: '🌧️', budget: '💸', logistics: '🧭', carbon: '🌱' }

const str = (v) => (typeof v === 'string' ? v.trim() : '')
const severityOf = (f) => (SEVERITY_STYLES[f?.severity] ? f.severity : 'low')

/** The headline of a finding: new `title`, else the old `issue`. */
export const findingTitle = (f) => str(f?.title) || str(f?.issue)

/** Extra detail worth showing under the title (never a repeat of it). */
const findingDetail = (f) => {
  const detail = str(f?.detail)
  return detail && detail !== findingTitle(f) ? detail : ''
}

/** A high finding that no change to the itinerary fixes: only the traveller can act. */
export const isAdvisory = (f) => f?.severity === 'high' && f?.advisory === true

/** The advisories of a verdict, in the server's order (never dropped, never selectable). */
export function advisoryFindings(data) {
  const list = Array.isArray(data?.findings) ? data.findings : []
  return list
    .map((f, i) => ({ f: localizeEngineFinding(f), key: str(f?.id) || `advisory-${i}` }))
    .filter(({ f }) => f && typeof f === 'object' && isAdvisory(f) && findingTitle(f))
}

/**
 * What a rule-based fix changed (`mitigated[].fix`), in the reader's language;
 * the server's own sentence for an unknown code or an older backend.
 */
export function mitigatedResolution(m, t) {
  const fix = m?.fix
  const known = { moved: 1, swapped: 1, removed: 1 }
  if (!fix || typeof fix !== 'object' || !known[fix.code] || !str(fix.activity)) return str(m?.resolution)
  if (fix.from_day == null || (fix.code !== 'removed' && fix.to_day == null)) return str(m?.resolution)
  if (fix.code === 'swapped' && !str(fix.with_activity)) return str(m?.resolution)
  return t(`tripOptimization.review.fix.${fix.code}`, {
    activity: fix.activity, other: fix.with_activity, from: fix.from_day, to: fix.to_day,
  })
}

/**
 * The review loop's progress as one sentence. `progress` is the stream's
 * `agent_status` event for `stress_test` ({ phase, round, max_rounds, high });
 * without one (an older backend, or before the first round) a general line.
 */
export function reviewProgressText(progress, t) {
  const round = Number(progress?.round)
  const max = Number(progress?.max_rounds)
  const numbered = Number.isFinite(round) && round > 0 && Number.isFinite(max) && max > 0
  if (progress?.phase === 'fallback') return t('tripOptimization.review.progress.fallback')
  if (progress?.phase === 'checking' && numbered) return t('tripOptimization.review.progress.checking', { round, max })
  const high = Number(progress?.high)
  if (progress?.phase === 'revising' && numbered && Number.isFinite(high) && high > 0) {
    return t('tripOptimization.review.progress.revising', { round, max, count: high })
  }
  return t('tripOptimization.review.progress.start')
}

/** Shown while the review runs: what it is doing, in plain words (a live region). */
export function ReviewProgress({ progress = null, className = '' }) {
  const { t } = useTranslation('sections')
  return (
    <p role="status" aria-live="polite" data-tid="optimization.progress"
      className={`flex items-start gap-2 text-sm text-slate-600 break-words ${className}`}>
      <Loader2 size={15} className="animate-spin text-gray-400 shrink-0 mt-0.5" aria-hidden="true" />
      <span className="min-w-0">{reviewProgressText(progress, t)}</span>
    </p>
  )
}

/**
 * Findings the new backend wants the user to see: medium and low, plus any
 * high it could not mitigate (`unresolved: true`). Each gets a stable `key`
 * (the finding's `id`, else its position) for selection.
 */
export function optimizableFindings(data) {
  const list = Array.isArray(data?.findings) ? data.findings : []
  return list
    .map((f, i) => ({ f: localizeEngineFinding(f), key: str(f?.id) || `finding-${i}` }))
    .filter(({ f }) => f && typeof f === 'object' && findingTitle(f))
    .filter(({ f }) => !isAdvisory(f))
    .filter(({ f }) => f.severity !== 'high' || f.unresolved === true)
    .sort((a, b) => (SEVERITY_RANK[severityOf(a.f)] - SEVERITY_RANK[severityOf(b.f)]))
}

/** The re-plan patch (CONTRACTS C1 `optimizations`) for the selected findings. */
export function optimizationsPatch(selected) {
  return {
    optimizations: selected.slice(0, MAX_OPTIMIZATIONS).map(({ f, key }) => ({
      id: key,
      title: findingTitle(f),
      detail: str(f.suggestion) || str(f.detail) || null,
      category: str(f.category) || severityOf(f),
    })),
  }
}

function StressScoreRing({ score, overall }) {
  const safeScore = Math.max(0, Math.min(100, Number(score) || 0))
  const style = OVERALL_STYLES[overall] || OVERALL_STYLES.amber
  const r = 26
  const circ = 2 * Math.PI * r
  return (
    <div className="relative w-16 h-16 shrink-0">
      <svg viewBox="0 0 64 64" className="w-16 h-16 -rotate-90" aria-hidden="true">
        <circle cx="32" cy="32" r={r} fill="none" stroke="currentColor" strokeWidth="6" className="text-gray-100" />
        <circle cx="32" cy="32" r={r} fill="none" stroke="currentColor" strokeWidth="6" strokeLinecap="round"
          className={`${style.ring} transition-[stroke-dashoffset] duration-700 ease-out`} strokeDasharray={circ} strokeDashoffset={circ * (1 - safeScore / 100)} />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-sm font-bold text-slate-800">{safeScore}</span>
    </div>
  )
}

function SeverityChip({ f }) {
  const { t } = useTranslation('sections')
  const sev = SEVERITY_STYLES[severityOf(f)]
  const SevIcon = sev.icon
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full border ${sev.chip}`}>
      <SevIcon size={11} aria-hidden="true" /> {t(`stress.severity.${severityOf(f)}`)}
    </span>
  )
}

function FindingMeta({ f }) {
  const { t } = useTranslation('sections')
  return (
    <>
      {f?.category && (
        <span className="text-[11px] text-gray-500 font-medium">
          {CATEGORY_EMOJI[f.category] || '🔎'} {t(`stress.category.${f.category}`, { defaultValue: f.category })}
        </span>
      )}
      {(f?.day_number || f?.day_number === 0) && (
        <span className="text-[11px] bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full font-medium">{t('stress.day', { n: f.day_number })}</span>
      )}
    </>
  )
}

function FindingBody({ f }) {
  const detail = findingDetail(f)
  return (
    <>
      <p className="text-sm text-slate-800 mt-1.5 break-words">{findingTitle(f)}</p>
      {detail && <p className="text-xs text-gray-600 mt-1 break-words">{detail}</p>}
      {str(f?.suggestion) && (
        <p className="text-sm text-teal-700 mt-1 flex gap-1.5 break-words"><span className="shrink-0" aria-hidden="true">💡</span><span>{f.suggestion}</span></p>
      )}
    </>
  )
}

/** Today's read-only list (old backend, or a re-check of an edited plan). */
function ClassicFindings({ findings }) {
  const { t } = useTranslation('sections')
  if (findings.length === 0) return <p className="text-sm text-gray-500">{t('stress.none')}</p>
  return (
    <ul className="space-y-3">
      {findings.map((f, i) => (
        <li key={i} className="border border-gray-100 rounded-xl p-3 bg-white shadow-sm">
          <div className="flex items-center gap-2 flex-wrap">
            <SeverityChip f={f} />
            <FindingMeta f={f} />
          </div>
          <FindingBody f={f} />
        </li>
      ))}
    </ul>
  )
}

function ResolvedPanel({ mitigated, iterations }) {
  const { t } = useTranslation('sections')
  const items = mitigated
  if (items.length === 0) return null
  return (
    <details data-tid="optimization.resolved" className="group rounded-xl border border-emerald-200 bg-emerald-50/60 open:bg-emerald-50">
      <summary className="flex items-center gap-2 px-3 py-2.5 min-h-[44px] cursor-pointer select-none list-none [&::-webkit-details-marker]:hidden rounded-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400">
        <ShieldCheck size={16} className="text-emerald-600 shrink-0" aria-hidden="true" />
        <span className="text-sm font-semibold text-emerald-800 flex-1 min-w-0">{t('tripOptimization.resolvedTitle', { count: items.length })}</span>
        <ChevronDown size={16} className="text-emerald-600 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
      </summary>
      <div className="px-3 pb-3">
        <p className="text-xs text-emerald-800/80 mb-2">{t('tripOptimization.resolvedBlurb')}</p>
        <ul className="space-y-2">
          {items.map((m, i) => (
            <li key={str(m.id) || i} className="flex gap-2 rounded-lg bg-white/80 border border-emerald-100 p-2.5">
              <CheckCircle2 size={16} className="text-emerald-600 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="min-w-0">
                {str(m.title) && <p className="text-sm text-slate-800 break-words"><span className="line-through decoration-emerald-400/70 decoration-1">{m.title}</span></p>}
                {mitigatedResolution(m, t) && <p className="text-xs text-emerald-800 mt-0.5 break-words"><span className="font-semibold">{t('tripOptimization.fixedLabel')}</span> {mitigatedResolution(m, t)}</p>}
              </div>
            </li>
          ))}
        </ul>
        {Number(iterations) > 0 && (
          <p className="text-[11px] text-emerald-700/80 mt-2">{t('tripOptimization.iterations', { count: Number(iterations) })}</p>
        )}
      </div>
    </details>
  )
}

/**
 * What only the traveller can act on: sentences, with what to do. No severity
 * pill, no card per item and nothing to select: a re-plan cannot change these.
 */
function AdvisoryNotes({ entries }) {
  const { t } = useTranslation('sections')
  if (entries.length === 0) return null
  return (
    <section data-tid="optimization.advisories" aria-label={t('tripOptimization.review.advisoryTitle')}
      className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
      <h4 className="text-sm font-semibold text-slate-800">{t('tripOptimization.review.advisoryTitle')}</h4>
      <p className="text-xs text-slate-600 mt-0.5">{t('tripOptimization.review.advisoryBlurb')}</p>
      <ul className="mt-2 space-y-2.5">
        {entries.map(({ f, key }) => (
          <li key={key} className="min-w-0">
            <p className="text-sm text-slate-800 break-words">{findingTitle(f)}</p>
            {findingDetail(f) && <p className="text-xs text-slate-600 mt-0.5 break-words">{findingDetail(f)}</p>}
            {str(f.suggestion) && (
              <p className="text-sm text-slate-800 mt-0.5 break-words"><span className="font-semibold">{t('tripOptimization.review.advisoryDo')}</span> {f.suggestion}</p>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function SelectableFindings({ entries, selectable, onReplan, onPendingChange, reviewed = false }) {
  const { t } = useTranslation('sections')
  const legendId = useId()
  const [picked, setPicked] = useState(() => new Set())
  const [sent, setSent] = useState(false)

  // A new audit (new keys) drops picks that no longer exist.
  const keys = useMemo(() => entries.map((e) => e.key).join('\u0000'), [entries])
  useEffect(() => {
    const live = new Set(keys ? keys.split('\u0000') : [])
    setPicked((prev) => {
      const next = new Set([...prev].filter((k) => live.has(k)))
      return next.size === prev.size ? prev : next
    })
    setSent(false)
  }, [keys])
  // If the re-plan never lands (error, cancelled), let the user try again.
  useEffect(() => {
    if (!sent) return undefined
    const id = setTimeout(() => setSent(false), 15000)
    return () => clearTimeout(id)
  }, [sent])

  const selected = entries.filter((e) => picked.has(e.key))
  const atCap = selected.length >= MAX_OPTIMIZATIONS
  // Item 4: report the selected optimizations to the page so any Re-plan button
  // re-plans with them, even if the user triggers the re-plan from elsewhere.
  const pickedKey = [...picked].join('\u0000')
  useEffect(() => {
    if (onPendingChange) onPendingChange(optimizationsPatch(selected))
  }, [onPendingChange, pickedKey, selected])
  const toggle = (key) => setPicked((prev) => {
    const next = new Set(prev)
    if (next.has(key)) next.delete(key)
    else if (next.size < MAX_OPTIMIZATIONS) next.add(key)
    return next
  })
  const selectAll = () => setPicked(new Set(entries.slice(0, MAX_OPTIMIZATIONS).map((e) => e.key)))
  const selectNone = () => setPicked(new Set())
  const replan = () => {
    if (!selected.length || sent) return
    setSent(true)
    onReplan(optimizationsPatch(selected))
  }

  const groups = ['high', 'medium', 'low']
    .map((sev) => ({ sev, items: entries.filter((e) => severityOf(e.f) === sev) }))
    .filter((g) => g.items.length > 0)

  const groupTitle = (sev) => (sev === 'high' ? t('tripOptimization.groupHigh') : t(`tripOptimization.group.${sev}`))

  const list = groups.map(({ sev, items }) => (
    <section key={sev} aria-label={groupTitle(sev)} className="space-y-2">
      <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-gray-500">
        {groupTitle(sev)} <span className="font-medium normal-case tracking-normal text-gray-400">· {items.length}</span>
      </h4>
      <ul className="space-y-2.5">
        {items.map(({ f, key }) => {
          const on = picked.has(key)
          const unresolved = f.severity === 'high'
          // With the review loop an open issue is a plain sentence on a calm
          // card: no "High" pill and no red. An older backend's keeps its look.
          const open = unresolved && reviewed
          const tone = on
            ? 'ring-2 ring-teal-400 border-teal-200 bg-teal-50/40'
            : open ? 'border-amber-200 bg-amber-50/40' : unresolved ? 'border-red-200 bg-red-50/40' : 'border-gray-100 bg-white'
          const card = `block rounded-xl border p-3 shadow-sm transition-colors ${tone}`
          const head = open ? (
            <div className="min-w-0">
              <p className="text-xs text-slate-700 break-words">{t('tripOptimization.review.openNote')}</p>
              <div className="flex items-center gap-2 flex-wrap mt-1"><FindingMeta f={f} /></div>
            </div>
          ) : (
            <div className="flex items-center gap-2 flex-wrap">
              <SeverityChip f={f} />
              {unresolved && (
                <span className="text-[11px] font-semibold text-red-700">{t('tripOptimization.unresolved')}</span>
              )}
              <FindingMeta f={f} />
            </div>
          )
          if (!selectable) return <li key={key} className={card}>{head}<FindingBody f={f} /></li>
          const disabled = !on && atCap
          return (
            <li key={key}>
              <label data-tid="optimization.pick" className={`${card} ${disabled ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer hover:border-teal-200'} flex gap-3`}>
                <input type="checkbox" checked={on} disabled={disabled} onChange={() => toggle(key)}
                  className="mt-1 h-5 w-5 shrink-0 scroll-mb-32 rounded border-gray-300 text-teal-600 accent-teal-600 focus-visible:ring-2 focus-visible:ring-teal-400" />
                <span className="min-w-0 flex-1">{head}<FindingBody f={f} /></span>
              </label>
            </li>
          )
        })}
      </ul>
    </section>
  ))

  if (!selectable) return <div className="space-y-4">{list}</div>

  return (
    <fieldset className="min-w-0 space-y-4" aria-describedby={`${legendId}-count`}>
      <legend id={legendId} className="sr-only">{t('tripOptimization.legend')}</legend>
      <div className="flex items-start justify-between gap-2 flex-wrap">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-800 flex items-center gap-1.5">
            <Sparkles size={15} className="text-teal-600" aria-hidden="true" />{t('tripOptimization.legend')}
          </p>
          <p className="text-xs text-gray-500 mt-0.5">{t('tripOptimization.hint')}</p>
        </div>
        <div className="flex items-center gap-1 text-xs">
          <button type="button" data-tid="optimization.select-all" onClick={selectAll} disabled={selected.length === Math.min(entries.length, MAX_OPTIMIZATIONS)}
            className="px-2.5 py-1.5 min-h-[36px] rounded-full font-semibold text-teal-700 hover:bg-teal-50 disabled:opacity-50 disabled:hover:bg-transparent">
            {t('tripOptimization.selectAll')}
          </button>
          <button type="button" data-tid="optimization.select-none" onClick={selectNone} disabled={selected.length === 0}
            className="px-2.5 py-1.5 min-h-[36px] rounded-full font-semibold text-gray-600 hover:bg-gray-100 disabled:opacity-50 disabled:hover:bg-transparent">
            {t('tripOptimization.selectNone')}
          </button>
        </div>
      </div>

      {list}

      <div className="sticky bottom-0 z-10 -mx-4 px-4 pt-3 pb-3 bg-gradient-to-t from-white via-white/95 to-white/0">
        <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:justify-between rounded-2xl border border-teal-100 bg-white/95 backdrop-blur p-2.5 shadow-lg shadow-teal-900/5">
          <p id={`${legendId}-count`} aria-live="polite" className="text-xs text-gray-600 px-1">
            {selected.length === 0
              ? t('tripOptimization.noneSelected')
              : t('tripOptimization.selectedCount', { count: selected.length })}
            {atCap && entries.length > MAX_OPTIMIZATIONS && <span className="block text-amber-700">{t('tripOptimization.cap', { max: MAX_OPTIMIZATIONS })}</span>}
          </p>
          <button type="button" data-tid="optimization.replan" onClick={replan} disabled={selected.length === 0 || sent}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[44px] rounded-xl text-sm font-semibold text-white bg-gradient-to-r from-teal-600 to-emerald-600 hover:from-teal-700 hover:to-emerald-700 shadow-sm disabled:from-gray-300 disabled:to-gray-300 disabled:text-gray-600 disabled:shadow-none disabled:cursor-not-allowed transition-colors">
            {sent
              ? <><Loader2 size={16} className="animate-spin" aria-hidden="true" />{t('tripOptimization.replanning')}</>
              : <><Wand2 size={16} aria-hidden="true" />{t('tripOptimization.replan', { count: selected.length })}</>}
          </button>
        </div>
      </div>
    </fieldset>
  )
}

/**
 * Trip Optimization section. `recheck` ({ data, stale }) is a re-run against
 * the edited itinerary; it only applies while the layout differs from the
 * original. `onReplan(patch)` re-runs the search with the selected suggestions;
 * it shows only when `/api/config` `features.optimization_replan` is true
 * (or `replanEnabled` says so explicitly).
 */
export function StressTestSection({
  data: original, layoutMoved = false, recheck = null, rechecking = false, recheckError = null, onRecheck,
  onReplan = null, replanEnabled, onPendingChange = null,
}) {
  const { t } = useTranslation('sections')
  const { config } = useClientConfig()
  const rechecked = layoutMoved && recheck?.data ? recheck : null
  const data = rechecked ? rechecked.data : original
  const flagOn = typeof replanEnabled === 'boolean' ? replanEnabled : config?.features?.optimization_replan === true
  const optimized = !!data && !data.error && Array.isArray(data.mitigated)
  const entries = useMemo(() => (optimized ? optimizableFindings(data) : []), [optimized, data])
  const advisoryEntries = useMemo(() => (optimized ? advisoryFindings(data) : []), [optimized, data])

  // A rendered section with no data means the stream finished without a
  // stress-test result — say so instead of showing an empty card.
  if (!data || data.error) return (
    <div className="p-4 text-sm text-gray-500">{t('stress.unavailable')}</div>
  )

  const overall = ['green', 'amber', 'red'].includes(data.overall) ? data.overall : 'amber'
  const style = OVERALL_STYLES[overall]
  const classic = optimized ? [] : (Array.isArray(data.findings)
    ? data.findings.map(localizeEngineFinding).filter((f) => f && typeof f === 'object')
      .sort((a, b) => (SEVERITY_RANK[a?.severity] ?? 3) - (SEVERITY_RANK[b?.severity] ?? 3))
    : [])
  const mitigated = optimized
    ? data.mitigated.filter((m) => m && typeof m === 'object' && (str(m.title) || str(m.resolution)))
    : []
  const iterations = Number(data.iterations) || 0
  // The rule-based budget check (arithmetic on the server, never the agent's)
  const budgetSentence = budgetCheckSentence(data.budget_check)
  const selectable = optimized && flagOn && typeof onReplan === 'function'
  // The review loop's own account of how it ended (absent on an older backend)
  const reviewed = optimized && typeof data.resolved === 'boolean'
  const openCount = reviewed && data.resolved === false
    ? entries.filter(({ f }) => f.severity === 'high').length : 0

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center gap-4 p-3 rounded-xl border border-gray-100 bg-gray-50/60">
        <StressScoreRing score={data.score} overall={overall} />
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className={`inline-block text-xs font-semibold px-2 py-0.5 rounded-full border ${style.chip}`}>{t(`stress.overall.${overall}`)}</span>
            {optimized && mitigated.length > 0 && (
              <span className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full border bg-emerald-50 text-emerald-700 border-emerald-200">
                <ShieldCheck size={12} aria-hidden="true" />{t('tripOptimization.fixedChip', { count: mitigated.length })}
              </span>
            )}
          </div>
          {data.summary && <p className="text-sm text-slate-700 mt-1.5">{data.summary}</p>}
          {openCount > 0 && <p className="text-xs text-slate-700 mt-1.5" data-testid="review-open">{t('tripOptimization.review.open', { count: openCount })}</p>}
          {budgetSentence && <p className="text-xs text-slate-700 mt-1.5" data-testid="budget-check">{budgetSentence}</p>}
          <p className="text-[11px] text-gray-400 mt-1">{t('stress.blurb')}</p>
          {layoutMoved && (rechecked ? (
            rechecked.stale
              ? <p className="text-[11px] text-amber-600 mt-1">{t('stress.staleNote')}</p>
              : <p className="text-[11px] text-teal-700 mt-1">{t('stress.checkedEdited')}</p>
          ) : (
            <p className="text-[11px] text-amber-600 mt-1">{t('stress.checkedOriginal')}</p>
          ))}
          {layoutMoved && (!rechecked || rechecked.stale) && (
            <button type="button" data-tid="stress.recheck" onClick={onRecheck} disabled={rechecking}
              className="mt-2 inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 disabled:opacity-60 disabled:cursor-default">
              {rechecking
                ? <><Loader2 size={12} className="animate-spin" aria-hidden="true" />{t('stress.rechecking')}</>
                : <><RefreshCw size={12} aria-hidden="true" />{t('stress.recheck')}</>}
            </button>
          )}
          {layoutMoved && recheckError && <p role="alert" className="text-[11px] text-rose-600 mt-1">{recheckError}</p>}
        </div>
      </div>

      {!optimized && <ClassicFindings findings={classic} />}

      {optimized && <ResolvedPanel mitigated={mitigated} iterations={iterations} />}

      {optimized && <AdvisoryNotes entries={advisoryEntries} />}

      {optimized && (entries.length === 0 ? (
        <p className="text-sm text-gray-500 flex items-center gap-1.5">
          <CheckCircle2 size={15} className="text-emerald-600 shrink-0" aria-hidden="true" />
          {/* With an advisory on screen "every high-risk issue is fixed" would not be true */}
          {advisoryEntries.length > 0
            ? t('tripOptimization.review.planClear')
            : mitigated.length > 0 ? t('tripOptimization.allClear') : t('stress.none')}
        </p>
      ) : (
        <SelectableFindings entries={entries} selectable={selectable} onReplan={onReplan} onPendingChange={onPendingChange} reviewed={reviewed} />
      ))}
    </div>
  )
}

export default StressTestSection
