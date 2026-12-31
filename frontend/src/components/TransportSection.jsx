import { useState } from 'react'
import { TrainFront, Bus, Car, Route, Check, Plus, Clock, Leaf, MapPin, ExternalLink, Info, Repeat } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { safeUrl } from '../utils/planPrint'
import { googleSearchUrl, googleMapsDirectionsUrl } from '../utils/liveResults'
import ItemDetailModal from './ItemDetailModal'

const MODE_ICON = { train: TrainFront, bus: Bus, car: Car, mixed: Route }
const LINK_REL = 'noopener noreferrer'

/** True when the payload carries at least one journey leg (never on error). */
export function hasTransport(data) {
  return !!(data && !data.error && Array.isArray(data.legs) && data.legs.length)
}

// Stable identity for a selected option (options carry no id).
const keyOf = (s) => `${s.from}|${s.to}|${s.mode}|${s.summary}`

// Human mode name, translated; falls back to the raw mode string.
const modeName = (mode, t) => {
  const key = { train: 'modeTrain', bus: 'modeBus', car: 'modeCar', mixed: 'modeMixed' }[mode]
  return key ? t(`howToGetThere.${key}`) : (mode || '')
}

// "per person" / "total" — only ever shown next to an actual figure.
const perLabel = (per, t) =>
  per === 'party' ? t('howToGetThere.perParty') : t('howToGetThere.perPerson')

// Transfers as a readable string, or null when unknown.
function transfersText(transfers, t) {
  if (typeof transfers !== 'number') return null
  return transfers === 0 ? t('howToGetThere.direct') : t('howToGetThere.transferCount', { count: transfers })
}

// A money sentence that is honest about what it covers. Never assumes USD: with
// no currency there is no figure, only the live/estimate label. (Matches
// utils/fareLabel.js spirit and the project's money-ledger rule.)
function priceSentence(price, t) {
  if (!price) return null
  const live = price.basis === 'live'
  const hasFigure = price.amount != null && !!price.currency
  const figure = hasFigure ? `${price.currency} ${price.amount}` : null
  const parts = []
  if (figure) parts.push(live ? figure : `≈ ${figure}`)
  parts.push(live ? t('howToGetThere.live') : t('howToGetThere.estimated'))
  if (hasFigure) parts.push(perLabel(price.per, t))
  return parts.filter(Boolean).join(' · ')
}

// Every option carries a source: its real booking_url when it is a web link,
// else a clearly-labelled web search ("Find routes online") — a search, never
// presented as an authoritative source. Mirrors the events section's fallback.
function optionSource(opt, leg) {
  const href = safeUrl(opt.booking_url)
  if (href) return { href, labelKey: 'howToGetThere.viewRoute' }
  const q = [leg.from, leg.to, opt.mode].filter(Boolean).join(' ')
  return { href: googleSearchUrl(q), labelKey: 'howToGetThere.findRoutesOnline' }
}

// One readable nearest-station line per relevant mode. Prefer the option's own
// mode; a `mixed` route legitimately spans several, so it shows every mode. A
// concrete mode with no matching access points shows none (rather than another
// mode's stations). Feature-detected end to end.
function stationLines(accessPoints, mode, t) {
  if (!accessPoints || typeof accessPoints !== 'object') return []
  const modes = accessPoints[mode] ? [mode] : (mode === 'mixed' ? Object.keys(accessPoints) : [])
  const lines = []
  for (const m of modes) {
    const ends = accessPoints[m] || {}
    const from = Array.isArray(ends.from) && ends.from[0]?.name
    const to = Array.isArray(ends.to) && ends.to[0]?.name
    const label = modeName(m, t) || m
    if (from && to) lines.push(`${label}: ${from} → ${to}`)
    else if (from) lines.push(`${label}: ${from}`)
    else if (to) lines.push(`${label}: ${to}`)
  }
  return lines
}

// The step-by-step route for one option, one readable line per segment:
// "Mode · from → to · operator · duration" (every blank dropped). Tolerant of a
// malformed `segments` value (not an array, non-object elements) so a bad field
// never drops the option; a segment with neither a hop nor a mode is skipped.
// Display only — never fabricates a leg the agent did not send.
function segmentLines(opt, t) {
  const segs = Array.isArray(opt?.segments) ? opt.segments : []
  const lines = []
  for (const s of segs) {
    if (!s || typeof s !== 'object') continue
    const from = typeof s.from === 'string' ? s.from.trim() : ''
    const to = typeof s.to === 'string' ? s.to.trim() : ''
    const hop = from && to ? `${from} → ${to}` : (from || to || '')
    const label = modeName(s.mode, t)
    if (!hop && !label) continue
    const operator = typeof s.operator === 'string' ? s.operator.trim() : ''
    const duration = typeof s.duration === 'string' ? s.duration.trim() : ''
    const parts = [label, hop, operator, duration].filter(Boolean)
    if (parts.length) lines.push(parts.join(' · '))
  }
  return lines
}

// A Google Maps directions link for one option's journey, or null when the
// endpoints are unknown. Prefers the leg's own endpoints, falling back to the
// first/last segment; intermediate segment stops become waypoints.
function transportMapsUrl(opt, leg) {
  const segs = Array.isArray(opt?.segments) ? opt.segments : []
  const firstFrom = segs.length && typeof segs[0]?.from === 'string' ? segs[0].from : ''
  const lastTo = segs.length && typeof segs[segs.length - 1]?.to === 'string' ? segs[segs.length - 1].to : ''
  const origin = (typeof leg?.from === 'string' && leg.from.trim()) || firstFrom
  const destination = (typeof leg?.to === 'string' && leg.to.trim()) || lastTo
  const waypoints = segs.slice(0, -1).map((s) => (typeof s?.to === 'string' ? s.to : '')).filter(Boolean)
  return googleMapsDirectionsUrl(origin, destination, opt?.mode, waypoints)
}

// Build the shared detail-modal content for one transport option. Reuses the
// same ItemDetailModal as every other section — no bespoke modal style. Every
// row is feature-detected; empty facts/rows drop out inside the modal.
function optionModalContent(payload, leg, t, notes) {
  const src = optionSource(payload, leg)
  const mapsUrl = transportMapsUrl(payload, leg)
  const rows = [{ type: 'facts', items: [
    { label: t('howToGetThere.modeLabel'), value: modeName(payload.mode, t) },
    { label: t('detail.duration'), value: payload.duration },
    { label: t('howToGetThere.transfersLabel'), value: transfersText(payload.transfers, t) },
    { label: t('detail.price'), value: priceSentence(payload.price, t) },
    {
      label: t('howToGetThere.carbon'),
      value: payload.carbon_kg != null ? `≈ ${payload.carbon_kg} ${t('howToGetThere.carbonUnit')}` : null,
    },
  ] }]
  // Step-by-step route from the option's segments (self-suppresses when empty).
  rows.push({ type: 'bullets', title: t('howToGetThere.routeSteps'), items: segmentLines(payload, t) })
  if (Array.isArray(payload.operators) && payload.operators.length) {
    rows.push({ type: 'chips', title: t('howToGetThere.operators'), items: payload.operators })
  }
  const stations = stationLines(leg.access_points, payload.mode, t)
  if (stations.length) rows.push({ type: 'bullets', title: t('howToGetThere.nearestStations'), items: stations })
  // Honest caveats from the section-level notes (self-suppresses when blank).
  rows.push({ type: 'paragraph', title: t('howToGetThere.goodToKnow'), text: notes || '' })
  // Google Maps directions link (the `links` row drops a null/non-http URL).
  rows.push({
    type: 'links',
    items: [{ url: mapsUrl, label: t('howToGetThere.openInMaps'), provider: 'Google Maps' }],
    newTabLabel: t('detailLinks.newTab', { ns: 'common' }),
  })
  return {
    title: payload.summary || modeName(payload.mode, t),
    subtitle: `${leg.from} → ${leg.to}`,
    kind: 'transport',
    accent: 'cyan',
    rows,
    bookingUrl: src.href,
    bookingLabel: t(src.labelKey),
  }
}

function AccessPoints({ ap, t }) {
  if (!ap) return null
  const rows = []
  for (const mode of Object.keys(ap)) {
    const ends = ap[mode] || {}
    for (const side of ['from', 'to']) {
      const list = Array.isArray(ends[side]) ? ends[side] : []
      if (list.length) {
        rows.push(
          <span key={`${mode}-${side}`} className="inline-flex items-center gap-1 text-[11px] text-gray-500 dark:text-gray-400">
            <MapPin size={10} className="text-cyan-500" />
            {t('howToGetThere.nearestStation')}: {list[0].name}
          </span>,
        )
      }
    }
  }
  if (!rows.length) return null
  return <div className="flex flex-wrap gap-x-3 gap-y-1 mt-2">{rows}</div>
}

const PILL_TONES = {
  gray: 'bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300',
  green: 'bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-300',
  amber: 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300',
}

// A small rounded chip — the app's standard pill language, used for every
// line-item fact (duration, transfers, price, carbon).
function Pill({ icon: Icon, tone = 'gray', children }) {
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${PILL_TONES[tone] || PILL_TONES.gray}`}>
      {Icon && <Icon size={10} aria-hidden="true" />}
      {children}
    </span>
  )
}

function PriceChip({ price, t }) {
  if (!price) return null
  const live = price.basis === 'live'
  const hasFigure = price.amount != null && !!price.currency
  const figure = hasFigure ? `${price.currency} ${price.amount}` : null
  const per = hasFigure ? ` · ${perLabel(price.per, t)}` : ''
  return (
    <Pill tone={live ? 'green' : 'amber'}>
      {live
        ? <>{figure ? `${figure} · ` : ''}{t('howToGetThere.live')}{per}</>
        : <>{figure ? `≈ ${figure} · ` : ''}{t('howToGetThere.estimated')}{per}</>}
    </Pill>
  )
}

export default function TransportSection({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null) // { payload, leg } | null
  const selected = selections?.transport || []
  const isSelected = (p) => selected.some((s) => keyOf(s) === keyOf(p))

  if (!hasTransport(data)) return null

  return (
    <div className="p-4 space-y-5">
      <ItemDetailModal
        open={!!detail}
        content={detail ? optionModalContent(detail.payload, detail.leg, t, data.notes) : null}
        isSelected={!!detail && isSelected(detail.payload)}
        onAddToPlan={onSelect && detail ? () => onSelect('transport', detail.payload) : undefined}
        onClose={() => setDetail(null)}
      />
      {data.legs.map((leg, li) => (
        <div key={li} className="space-y-3">
          <h3 className="text-sm font-bold text-gray-700 dark:text-gray-200 flex items-center gap-1.5">
            <Route size={14} className="text-cyan-600 dark:text-cyan-400" />
            {leg.from} → {leg.to}
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(leg.options || []).map((opt, oi) => {
              const Icon = MODE_ICON[opt.mode] || Route
              const payload = { from: leg.from, to: leg.to, ...opt }
              const sel = isSelected(payload)
              const src = optionSource(opt, leg)
              const mapsUrl = transportMapsUrl(opt, leg)
              return (
                <div
                  key={oi}
                  className={`border rounded-xl p-4 transition-all ${
                    sel
                      ? 'border-cyan-400 dark:border-cyan-500 ring-2 ring-cyan-300 dark:ring-cyan-700 bg-cyan-50 dark:bg-cyan-900/20'
                      : 'border-gray-200 dark:border-gray-700 hover:shadow-md'
                  }`}
                >
                  <div className="flex items-start justify-between mb-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="w-9 h-9 rounded-lg bg-cyan-100 text-cyan-700 dark:bg-cyan-900/40 dark:text-cyan-200 flex items-center justify-center shrink-0">
                        <Icon size={16} />
                      </span>
                      <div className="min-w-0">
                        <h4 className="font-semibold text-gray-900 dark:text-gray-100 text-sm truncate">{opt.summary || modeName(opt.mode, t)}</h4>
                      </div>
                    </div>
                    {onSelect && (
                      <button
                        type="button"
                        data-tid="results.transport.option.add"
                        aria-pressed={sel}
                        onClick={() => onSelect('transport', payload)}
                        className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${
                          sel
                            ? 'bg-cyan-600 text-white'
                            : 'bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300 hover:bg-cyan-100 hover:text-cyan-700 dark:hover:bg-cyan-900/40 dark:hover:text-cyan-200'
                        }`}
                      >
                        {sel ? <><Check size={11} /> {t('plan.added')}</> : <><Plus size={11} /> {t('plan.add')}</>}
                      </button>
                    )}
                  </div>

                  {/* Pills: duration · transfers · price · carbon (all feature-detected) */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    {opt.duration && <Pill icon={Clock}>{opt.duration}</Pill>}
                    {typeof opt.transfers === 'number' && (
                      <Pill icon={Repeat} tone={opt.transfers === 0 ? 'green' : 'gray'}>
                        {transfersText(opt.transfers, t)}
                      </Pill>
                    )}
                    <PriceChip price={opt.price} t={t} />
                    {opt.carbon_kg != null && (
                      <Pill icon={Leaf} tone="green">≈ {opt.carbon_kg} {t('howToGetThere.carbonUnit')}</Pill>
                    )}
                  </div>

                  {Array.isArray(opt.operators) && opt.operators.length > 0 && (
                    <p className="text-[11px] text-gray-500 dark:text-gray-400 mt-1.5 truncate">{opt.operators.join(' · ')}</p>
                  )}

                  {/* Actions: View details (shared modal) + source link */}
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-2.5">
                    <button
                      type="button"
                      data-tid="results.transport.option.details"
                      onClick={() => setDetail({ payload, leg })}
                      className="flex items-center gap-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-800 dark:hover:text-gray-100 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 rounded"
                    >
                      <Info size={11} /> {t('detail.view')}
                    </button>
                    <a
                      data-tid="results.transport.option.source"
                      href={src.href}
                      target="_blank"
                      rel={LINK_REL}
                      className="flex items-center gap-1 text-xs text-cyan-600 dark:text-cyan-300 hover:text-cyan-800 dark:hover:text-cyan-200 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 rounded"
                    >
                      <ExternalLink size={11} /> {t(src.labelKey)}
                    </a>
                    {mapsUrl && (
                      <a
                        data-tid="results.transport.option.maps"
                        href={mapsUrl}
                        target="_blank"
                        rel={LINK_REL}
                        className="flex items-center gap-1 text-xs text-cyan-600 dark:text-cyan-300 hover:text-cyan-800 dark:hover:text-cyan-200 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 rounded"
                      >
                        <MapPin size={11} /> {t('howToGetThere.openInMaps')}
                      </a>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
          {/* Nearest-station skeleton: once per leg (shows during the Phase-0
              static phase when the leg has no options yet, and never duplicated
              across option cards). */}
          <AccessPoints ap={leg.access_points} t={t} />
        </div>
      ))}
      {data.notes && <p className="text-xs text-gray-500 dark:text-gray-400 italic">{data.notes}</p>}
    </div>
  )
}
