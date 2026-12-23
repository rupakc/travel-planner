import { ShieldCheck, Landmark, Zap, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { computePlanTrust } from '../utils/planTrust'

/**
 * Trip-level trust rollup for the My Plan drawer and the print/export view.
 * Reads the verification already carried by the selected items (nothing new is
 * fetched or invented) and states, at the booking moment, how much of the plan
 * is independently confirmed, how many prices are estimates, and whether the
 * visa / emergency facts come from official sources.
 *
 * Renders nothing when no verifiable items are selected, so the drawer stays
 * calm (same convention as CostBreakdown).
 *
 * @param {object} selections  the My Plan selections
 * @param {object} sections    results keyed by section name (visa, emergency_card, forex, …)
 * @param {boolean} plain       true = static markup for the print/PDF page (no hover)
 */
export default function TripTrustSummary({ selections, sections = null, plain = false }) {
  const { t } = useTranslation('plan')
  const trust = computePlanTrust(selections, sections)
  if (!trust.total) return null

  const pct = Math.round((trust.confirmed / trust.total) * 100)
  const officialFacts = trust.officialFacts || {}
  // The sentence names both, so both must be official
  const visaAndEmergency = officialFacts.visa && officialFacts.emergency

  return (
    <section className="border border-gray-200 rounded-xl p-3" aria-labelledby="trust-summary-heading" data-tid="plan.trust">
      <h3 id="trust-summary-heading" className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2 flex items-center gap-1.5">
        <ShieldCheck size={12} className="text-emerald-600" aria-hidden="true" /> {t('trust.heading')}
      </h3>

      <div className="flex h-2.5 rounded-full overflow-hidden bg-gray-100" role="img"
        aria-label={t('trust.confirmed', { confirmed: trust.confirmed, total: trust.total })}>
        <div className="bg-emerald-500" style={{ width: `${pct}%` }} />
      </div>

      <p className="mt-2 text-xs font-medium text-gray-800">
        {t('trust.confirmed', { confirmed: trust.confirmed, total: trust.total })}
      </p>

      <ul className="mt-1.5 space-y-1">
        {trust.live > 0 && (
          <li className="flex items-center gap-1.5 text-[11px] text-emerald-700">
            <Zap size={11} className="shrink-0" aria-hidden="true" /> {t('trust.live', { count: trust.live })}
          </li>
        )}
        {visaAndEmergency && (
          <li className="flex items-center gap-1.5 text-[11px] text-teal-700">
            <Landmark size={11} className="shrink-0" aria-hidden="true" /> {t('trust.officialFacts')}
          </li>
        )}
        {trust.estimatedPrices > 0 && (
          <li className="flex items-center gap-1.5 text-[11px] text-gray-500">
            <Info size={11} className="shrink-0" aria-hidden="true" /> {t('trust.estimates', { count: trust.estimatedPrices })}
          </li>
        )}
      </ul>

      {!plain && (
        <p className="mt-2 text-[11px] leading-snug text-gray-400">{t('trust.note')}</p>
      )}
    </section>
  )
}
