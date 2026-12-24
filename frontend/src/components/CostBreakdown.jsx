import { Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { fmtNumber } from '../i18n/format'
import { useAirportCities } from '../hooks/useAirportCities'
import { planCostDetail, stopName, unknownNames, unplacedHotels } from '../utils/planHelpers'

// Literal class names so Tailwind keeps them; hues match the plan drawer cards
const COLORS = {
  flights: 'bg-sky-500',
  hotel: 'bg-purple-500',
  activities: 'bg-green-500',
  sim: 'bg-pink-500',
}

const usd = (n) => fmtNumber(n, { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

const percentLabel = (share) => (share > 0 && share < 0.005 ? '<1%' : `${Math.round(share * 100)}%`)

/**
 * Where the plan's money goes: a stacked bar plus one row per category, for
 * the whole party. Under the rows, in plain sentences: who and what the
 * total is for, that AI-written prices are estimates, which items have no
 * price (they are not counted, and never shown as $0), and what is left out.
 * On a multi-city trip the hotel line says which city's nights it is for,
 * and a city with no hotel picked is named among the items without a price.
 */
export default function CostBreakdown({ selections, searchData }) {
  const { t } = useTranslation('plan')
  // Stops are kept as airport codes: name them as cities where they show
  const cityOf = useAirportCities(searchData?.destinations || [])
  const detail = planCostDetail(selections, searchData)
  const { parts, total, party, unknown, assumptions } = detail
  if (!parts.length && !unknown.length) return null
  const label = (p) => t(`cost.cat.${p.key}`, { defaultValue: p.label })
  const how = (p) => {
    if (p.key === 'flights') {
      const live = p.lines.filter((l) => l.params?.party_total !== undefined).length
      if (live === p.lines.length) return t('cost.how.flightParty')
      if (live === 0) return party.travellers > 1 ? t('cost.how.perPerson', { n: party.travellers }) : null
      return t('cost.how.flightMixed')
    }
    if (p.key === 'hotel' && p.lines.length > 0 && p.lines.every((l) => l.params?.nightly !== undefined)) {
      // The nights the line was priced for: its own city's on a multi-city trip
      const { nights, city, stop, visit } = p.lines[0].params
      const where = city === undefined ? '' : stopName(city, cityOf)
      if (!where) return t('cost.how.hotel', { nights, rooms: party.rooms })
      // a city the trip comes to twice: say which stop this stay is
      return visit !== undefined
        ? t('cost.how.hotelCityStop', { city: where, stop: stop + 1, nights, rooms: party.rooms })
        : t('cost.how.hotelCity', { city: where, nights, rooms: party.rooms })
    }
    if (p.key === 'activities' && party.travellers > 1) return t('cost.how.perPerson', { n: party.travellers })
    return null
  }
  const names = unknownNames(unknown, t, cityOf)
  const unplaced = unplacedHotels(unknown, t)

  return (
    <section className="border border-gray-200 rounded-xl p-3" aria-labelledby="cost-breakdown-heading">
      <h3 id="cost-breakdown-heading" className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">{t('cost.heading')}</h3>

      {parts.length > 0 && (
        <>
          <div className="flex h-2.5 rounded-full overflow-hidden bg-gray-100 gap-px" role="img"
            aria-label={parts.map(p => `${label(p)} ${percentLabel(p.amount / total)}`).join(', ')}>
            {parts.map(p => (
              <div key={p.key} className={COLORS[p.key]} style={{ width: `${(p.amount / total) * 100}%` }} />
            ))}
          </div>

          <ul className="mt-2.5 space-y-1">
            {parts.map((p, i) => (
              <li key={p.key} className="flex items-start gap-2 text-xs">
                <span className={`mt-1 w-2 h-2 rounded-full shrink-0 ${COLORS[p.key]}`} aria-hidden="true" />
                <span className="flex-1 min-w-0">
                  <span className={i === 0 ? 'font-semibold text-gray-800' : 'text-gray-600'}>{label(p)}</span>
                  {how(p) && <span className="block text-[11px] text-gray-500">{how(p)}</span>}
                </span>
                <span className="tabular-nums text-gray-800 font-medium">{usd(p.amount)}</span>
                <span className="tabular-nums text-gray-500 w-9 text-right">{percentLabel(p.amount / total)}</span>
              </li>
            ))}
          </ul>
        </>
      )}

      <div className="mt-2 space-y-1 text-[11px] text-gray-600" data-testid="cost-notes" role="status">
        {parts.length > 0 && (
          <p>
            {t('cost.party', { count: party.travellers })}
            {detail.perPerson !== null && <> · {t('cost.perPerson', { amount: usd(detail.perPerson) })}</>}
          </p>
        )}
        {detail.byEstimates && <p>{t(detail.allEstimates ? 'cost.byEstimates' : 'cost.someEstimates')}</p>}
        {unknown.length > 0 && (
          <p className="text-gray-800" data-testid="cost-unknown">
            {t('cost.unknown', { count: unknown.length, names: names.join(', ') })}
          </p>
        )}
        {unplaced.map((name) => (
          <p key={name} className="text-gray-800" data-testid="cost-hotel-city">{t('cost.hotelCity', { name })}</p>
        ))}
        {assumptions.includes('rooms_default') && <p>{t('cost.assume.rooms', { count: party.rooms })}</p>}
        {assumptions.includes('children_full_price') && <p>{t('cost.assume.children')}</p>}
        {assumptions.includes('live_fare_all_adults') && <p>{t('cost.assume.liveAdults')}</p>}
        {assumptions.includes('travellers_default') && <p>{t('cost.assume.travellers')}</p>}
        <p className="flex items-start gap-1 text-gray-500">
          <Info size={10} className="mt-0.5 shrink-0" /> {t('cost.notIncluded')}
        </p>
      </div>
    </section>
  )
}
