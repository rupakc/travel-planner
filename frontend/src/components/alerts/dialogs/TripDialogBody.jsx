import { Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatPrice } from '../../../utils/priceWatch'
import { costHow, unknownNames } from '../../../utils/planHelpers'
import { estimateCount, liveCount, rowPrice, totalDifference, tripRows, tripUnpriced } from '../../../utils/tripWatch'
import TripBadge from '../TripBadge'

function Note({ children }) {
  return (
    <p className="mt-2 flex items-start gap-1.5 text-xs text-slate-500">
      <Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{children}</span>
    </p>
  )
}

/**
 * Trip body of the price-watch dialog. Before watching: what the plan costs
 * now, by category and in total, exactly as My Plan counts it
 * (`preview.cost`, the money ledger), with the items that have no price
 * named (never shown as $0), and how live prices are found. Once watched:
 * each part with its price and a Live / Estimate badge, the total being
 * watched, and the parts that total does not cover.
 */
export default function TripDialogBody({ preview = {}, watch = null }) {
  const { t } = useTranslation(['alerts', 'plan'])
  const tp = (key, opts) => t(`plan:${key}`, opts)
  if (!watch) {
    const parts = preview.parts || []
    const cost = preview.cost || null
    const unknown = cost?.unknown || []
    const assumed = cost?.assumptions || []
    const how = (p) => (cost && p.cost ? costHow(p.cost, cost.party, tp) : null)
    return (
      <div className="mt-3 rounded-xl bg-slate-50 px-4 py-3">
        <p className="text-sm font-medium text-slate-700">{t('trip.yourPlan')}</p>
        {parts.length > 0 && (
          <ul className="mt-1.5 space-y-1 text-xs text-slate-600">
            {parts.map(p => (
              <li key={p.key} className="flex justify-between gap-3">
                <span className="min-w-0">
                  {p.label}
                  {how(p) && <span className="block text-[11px] text-slate-500">{how(p)}</span>}
                  {p.tracked && <span className="block text-[11px] text-slate-500">{t('trip.note.cheapest')}</span>}
                </span>
                <span className="shrink-0 tabular-nums">{formatPrice(p.amount)}</span>
              </li>
            ))}
            {cost && cost.total > 0 && (
              <li className="flex justify-between gap-3 border-t border-slate-200 pt-1 font-semibold text-slate-700" data-testid="trip-preview-total">
                <span>{t('trip.total')}</span>
                <span className="shrink-0 tabular-nums">{formatPrice(cost.total)}</span>
              </li>
            )}
          </ul>
        )}
        {cost && (
          <div className="mt-2 space-y-1 text-[11px] text-slate-600" data-testid="trip-preview-notes">
            {parts.length > 0 && (
              <p>
                {tp('cost.party', { count: cost.party.travellers })}
                {cost.perPerson !== null && <> · {tp('cost.perPerson', { amount: formatPrice(cost.perPerson) })}</>}
              </p>
            )}
            {cost.byEstimates && <p>{tp(cost.allEstimates ? 'cost.byEstimates' : 'cost.someEstimates')}</p>}
            {unknown.length > 0 && (
              <p className="break-words text-slate-800" data-testid="trip-preview-unknown">
                {tp('cost.unknown', { count: unknown.length, names: unknownNames(unknown, tp).join(', ') })}
              </p>
            )}
            {assumed.includes('rooms_default') && <p>{tp('cost.assume.rooms', { count: cost.party.rooms })}</p>}
            {assumed.includes('children_full_price') && <p>{tp('cost.assume.children')}</p>}
            {assumed.includes('live_fare_all_adults') && <p>{tp('cost.assume.liveAdults')}</p>}
            {assumed.includes('travellers_default') && <p>{tp('cost.assume.travellers')}</p>}
            <p>{tp('cost.notIncluded')}</p>
          </div>
        )}
        <Note>
          {t('trip.lookup')} {t('trip.estimatesNote')}
        </Note>
      </div>
    )
  }

  const rows = tripRows(watch)
  const unpriced = tripUnpriced(watch)
  const diff = totalDifference(watch, preview.planTotal)
  const total = watch.last_price ?? watch.baseline_price
  const live = liveCount(rows)
  const estimates = estimateCount(rows)
  return (
    <div className="text-sm text-slate-700">
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full min-w-[16rem] text-left text-xs">
          <caption className="mb-1 text-left text-xs font-medium text-slate-600">
            {t('trip.caption', { live, count: estimates })}
          </caption>
          <thead className="sr-only">
            <tr><th scope="col">{t('trip.part')}</th><th scope="col">{t('trip.price')}</th><th scope="col">{t('trip.kind')}</th></tr>
          </thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.id} className="border-t border-emerald-100/80 first:border-t-0">
                <th scope="row" className="py-1 pr-2 font-normal">
                  {r.label}
                  {r.detail && <span className="block text-[10px] text-slate-500">{r.detail}</span>}
                </th>
                <td className="py-1 pr-2 text-right tabular-nums">
                  {rowPrice(r)}
                  {r.in_total === false && <span className="block text-[10px] text-slate-500">{t('trip.notInTotal')}</span>}
                </td>
                <td className="py-1 text-right"><TripBadge row={r} /></td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-emerald-200 font-semibold">
              <th scope="row" className="pt-1.5 pr-2 text-left">{t('trip.total')}</th>
              <td className="pt-1.5 pr-2 text-right tabular-nums">{formatPrice(total)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      {unpriced.length > 0 && (
        <p data-testid="trip-unpriced" className="mt-2 text-xs text-slate-800 break-words">
          {tp('cost.unknown', { count: unpriced.length, names: unknownNames(unpriced, tp).join(', ') })}
        </p>
      )}
      {diff && (
        <p data-testid="trip-total-diff" className="mt-2 text-xs text-slate-600">
          {t(diff.delta < 0 ? 'trip.diffLess' : 'trip.diffMore', {
            amount: formatPrice(Math.abs(diff.delta)),
            plan: formatPrice(diff.plan),
            tail: diff.reasons.length ? `: ${diff.reasons.join('; ')}.` : '.',
          })}
        </p>
      )}
      <Note>{t('trip.estimatesNote')} {t('trip.alertsNote')}</Note>
    </div>
  )
}
