import { TrainFront, Bus, Car, Route, Check, Plus, Clock, Leaf, MapPin } from 'lucide-react'
import { useTranslation } from 'react-i18next'

const MODE_ICON = { train: TrainFront, bus: Bus, car: Car, mixed: Route }

/** True when the payload carries at least one journey leg (never on error). */
export function hasTransport(data) {
  return !!(data && !data.error && Array.isArray(data.legs) && data.legs.length)
}

// Stable identity for a selected option (options carry no id).
const keyOf = (s) => `${s.from}|${s.to}|${s.mode}|${s.summary}`

function AccessPoints({ ap, t }) {
  if (!ap) return null
  const rows = []
  for (const mode of Object.keys(ap)) {
    const ends = ap[mode] || {}
    for (const side of ['from', 'to']) {
      const list = Array.isArray(ends[side]) ? ends[side] : []
      if (list.length) {
        rows.push(
          <span key={`${mode}-${side}`} className="inline-flex items-center gap-1 text-[11px] text-gray-500">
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

function PriceChip({ price, t }) {
  if (!price) return null
  const live = price.basis === 'live'
  const amount = price.amount != null ? `${price.currency || 'USD'} ${price.amount}` : null
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${
        live ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'
      }`}
    >
      {live
        ? <>{amount ? `${amount} · ` : ''}{t('howToGetThere.live')}</>
        : <>{amount ? `≈ ${amount} · ` : ''}{t('howToGetThere.estimated')}</>}
    </span>
  )
}

export default function TransportSection({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  if (!hasTransport(data)) return null
  const selected = selections?.transport || []

  return (
    <div className="p-4 space-y-5">
      {data.legs.map((leg, li) => (
        <div key={li} className="space-y-3">
          <h3 className="text-sm font-bold text-gray-700 flex items-center gap-1.5">
            <Route size={14} className="text-cyan-600" />
            {leg.from} → {leg.to}
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {(leg.options || []).map((opt, oi) => {
              const Icon = MODE_ICON[opt.mode] || Route
              const payload = { from: leg.from, to: leg.to, ...opt }
              const isSelected = selected.some((s) => keyOf(s) === keyOf(payload))
              return (
                <div
                  key={oi}
                  className={`border rounded-xl p-4 transition-all ${
                    isSelected ? 'border-cyan-400 ring-2 ring-cyan-300 bg-cyan-50' : 'border-gray-200 hover:shadow-md'
                  }`}
                >
                  <div className="flex items-start justify-between mb-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="w-9 h-9 rounded-lg bg-cyan-100 text-cyan-700 flex items-center justify-center shrink-0">
                        <Icon size={16} />
                      </span>
                      <div className="min-w-0">
                        <h4 className="font-semibold text-gray-900 text-sm truncate">{opt.summary || opt.mode}</h4>
                        <div className="flex items-center gap-2 mt-0.5">
                          {opt.duration && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-gray-500">
                              <Clock size={10} /> {opt.duration}
                            </span>
                          )}
                          {typeof opt.transfers === 'number' && (
                            <span className="text-[11px] text-gray-500">
                              {opt.transfers === 0
                                ? t('howToGetThere.direct')
                                : `${opt.transfers} ${t('howToGetThere.transfers')}`}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                    {onSelect && (
                      <button
                        type="button"
                        data-tid="results.transport.option.add"
                        onClick={() => onSelect('transport', payload)}
                        className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${
                          isSelected ? 'bg-cyan-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-cyan-100 hover:text-cyan-700'
                        }`}
                      >
                        {isSelected ? <><Check size={11} /> {t('plan.added')}</> : <><Plus size={11} /> {t('plan.add')}</>}
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <PriceChip price={opt.price} t={t} />
                    {opt.carbon_kg != null && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-gray-500">
                        <Leaf size={10} className="text-green-600" />
                        ≈ {opt.carbon_kg} {t('howToGetThere.carbonUnit')}
                      </span>
                    )}
                  </div>
                  {Array.isArray(opt.operators) && opt.operators.length > 0 && (
                    <p className="text-[11px] text-gray-500 mt-1 truncate">{opt.operators.join(' · ')}</p>
                  )}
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
      {data.notes && <p className="text-xs text-gray-500 italic">{data.notes}</p>}
    </div>
  )
}
