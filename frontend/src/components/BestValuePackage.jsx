import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { fmtNumber } from '../i18n/format'
import { Package, Plane, Hotel, MapPin, Smartphone, Footprints, Landmark, Check, Undo2, Info } from 'lucide-react'
import { useAirportCities } from '../hooks/useAirportCities'
import { safeUrl } from '../utils/planPrint'
import { computePlanCost, planCostDetail, sameFlight, unknownNames } from '../utils/planHelpers'
import { partySize } from '../utils/tripCost'
import { isPackageApplied, packageConflicts } from '../utils/bestValuePackage'
import { tourAboutRows } from '../utils/tourAbout'
import ItemDetailModal from './ItemDetailModal'

const usd = (n) => fmtNumber(Number(n), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

const ICONS = {
  flight: Plane,
  flights: Plane,
  hotel: Hotel,
  activities: MapPin,
  walking_tours: Footprints,
  places_to_see: Landmark,
  sim: Smartphone,
}

const known = (n) => n != null && n !== '' && Number.isFinite(Number(n))

function describe({ type, item }, t) {
  const it = item || {}
  switch (type) {
    case 'flight':
    case 'flights': {
      const airline = it.outbound?.airline ?? it.airline
      const number = it.outbound?.flight_number ?? it.flight_number
      return {
        name: [airline, number].filter(Boolean).join(' ') || t('best.flight'),
        href: it.booking_url,
        price: known(it.price_usd) ? usd(it.price_usd) : null,
      }
    }
    case 'hotel':
      return {
        name: it.name,
        href: it.booking_url,
        price: known(it.price_per_night_usd) ? t('best.perNight', { price: usd(it.price_per_night_usd) }) : null,
      }
    case 'activities':
      return {
        name: it.name,
        href: it.booking_url,
        price: known(it.price_usd) ? (Number(it.price_usd) === 0 ? t('best.free') : usd(it.price_usd)) : null,
      }
    case 'walking_tours':
      return { name: it.name, href: it.url, price: null }
    case 'places_to_see':
      return { name: it.name, href: it.info_url, price: null }
    case 'sim':
      return {
        name: [it.provider, it.plan_name].filter(Boolean).join(' ') || t('best.simPlan'),
        href: it.url,
        price: known(it.price_usd) ? usd(it.price_usd) : null,
      }
    default:
      return { name: it.name || '', href: null, price: null }
  }
}

const joinLabels = (labels, t) =>
  labels.length < 2
    ? labels.join('')
    : t('best.listAnd', { head: labels.slice(0, -1).join(t('best.listSep')), last: labels[labels.length - 1] })

// package entry type → modal kind / accent
const KIND_OF = { flight: 'flight', flights: 'flight', hotel: 'hotel', activities: 'activity', walking_tours: 'walkingTour', places_to_see: 'place', sim: 'place' }
const ACCENT_OF = { flight: 'sky', flights: 'sky', hotel: 'purple', activities: 'green', walking_tours: 'green', places_to_see: 'green', sim: 'teal' }

// Is this package entry already in My Plan?
function entrySelected(entry, selections) {
  const it = entry.item || {}
  switch (entry.type) {
    case 'flight': return !!selections.flight && (selections.flight === it || (!!it.booking_url && selections.flight.booking_url === it.booking_url))
    case 'flights': return (selections.flights || []).some((f) => f === it || sameFlight(f, it))
    case 'hotel': return !!selections.hotel && selections.hotel.name === it.name
    case 'activities': return (selections.activities || []).some((a) => a.name === it.name)
    case 'walking_tours': return (selections.walking_tours || []).some((x) => x.url === it.url)
    case 'places_to_see': return (selections.places_to_see || []).some((p) => p.name === it.name)
    case 'sim': return !!selections.sim && (selections.sim === it || selections.sim.plan_name === it.plan_name)
    default: return false
  }
}

// Build the detail-modal `content` for one package entry. `t` = plan ns,
// `tr` = results ns (shared detail.* labels). Every row is feature-detected.
function entryModalContent(entry, t, tr) {
  const it = entry.item || {}
  const { name, href, price } = describe(entry, t)
  const facts = []
  const pushF = (label, value) => { if (value != null && value !== '') facts.push({ label, value }) }
  switch (entry.type) {
    case 'flight':
    case 'flights': {
      const leg = it.outbound || it
      pushF(tr('detail.airline'), [leg.airline, leg.flight_number].filter(Boolean).join(' ') || null)
      pushF(tr('detail.price'), known(it.price_usd) ? usd(it.price_usd) : null)
      pushF(tr('detail.departs'), leg.departure_time)
      pushF(tr('detail.arrives'), leg.arrival_time)
      break
    }
    case 'hotel':
      pushF(tr('detail.price'), price)
      pushF(tr('detail.rating'), it.review_score ? `${it.review_score}/10` : null)
      pushF(tr('detail.neighborhood'), it.location)
      break
    case 'activities':
      pushF(tr('detail.price'), price)
      pushF(tr('detail.duration'), it.duration_hours ? tr('activities.hours', { h: it.duration_hours }) : null)
      pushF(tr('detail.category'), it.category)
      break
    case 'walking_tours':
      pushF(tr('detail.duration'), it.duration)
      pushF(tr('detail.provider'), it.provider)
      break
    case 'places_to_see':
      pushF(tr('detail.category'), it.category)
      pushF(tr('detail.visitDuration'), it.visit_duration_hours ? tr('places.approxHours', { h: it.visit_duration_hours }) : null)
      break
    case 'sim':
      pushF(tr('detail.price'), known(it.price_usd) ? usd(it.price_usd) : null)
      break
    default:
      pushF(tr('detail.price'), price)
  }
  const rows = []
  if (facts.length) rows.push({ type: 'facts', items: facts })
  if (it.amenities?.length) rows.push({ type: 'chips', title: tr('detail.amenities'), items: it.amenities })
  if (it.highlights?.length) rows.push({ type: 'bullets', title: tr('detail.highlights'), items: it.highlights })
  if (entry.type === 'walking_tours') {
    // Same complete About as the Walking tours section (full page text, labelled AI text).
    rows.push(...tourAboutRows(it, tr, { summary: false }))
  } else {
    const desc = it.description || it.why_pick || it.why_visit
    if (desc) rows.push({ type: 'paragraph', title: tr('detail.about'), text: desc })
  }
  if (entry.reason) rows.push({ type: 'paragraph', title: tr('detail.whyPick'), text: entry.reason })
  const informational = entry.type === 'places_to_see' || entry.type === 'sim'
  return {
    title: name, subtitle: price, kind: KIND_OF[entry.type] || 'package', accent: ACCENT_OF[entry.type] || 'teal', rows,
    bookingUrl: href, bookingLabel: informational ? tr('detail.visitSite') : tr('detail.book'),
  }
}

function Row({ entry, onDetails }) {
  const { t } = useTranslation('plan')
  const { t: tr } = useTranslation('results')
  const Icon = ICONS[entry.type] || MapPin
  const { name, href, price } = describe(entry, t)
  const safe = href ? safeUrl(href) : null
  const label = safe ? (
    <a
      href={safe}
      data-tid="plan.best-item-link"
      target="_blank"
      rel="noopener noreferrer"
      className="text-sm font-semibold text-gray-800 hover:text-teal-700 hover:underline break-words focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 rounded"
    >
      {name}
    </a>
  ) : (
    <span className="text-sm font-semibold text-gray-800 break-words">{name}</span>
  )
  return (
    <li className="flex items-start gap-3 py-2">
      <div className="w-7 h-7 shrink-0 rounded-lg bg-teal-50 flex items-center justify-center">
        <Icon size={14} className="text-teal-600" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          {label}
          {entry.city && (
            <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-full bg-gray-100 text-gray-600">{entry.city}</span>
          )}
          {price && <span className="text-xs font-semibold text-teal-700">{price}</span>}
        </div>
        <p className="text-xs text-gray-500">{entry.reason}</p>
        <button
          type="button"
          data-tid="plan.best-details"
          onClick={() => onDetails(entry)}
          className="mt-1 inline-flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 rounded"
        >
          <Info size={12} /> {tr('detail.view')}
        </button>
      </div>
    </li>
  )
}

export default function BestValuePackage({ pkg, selections, searchData, onApply, onUndo, canUndo, disabledReason, embedded = false, onSelect }) {
  const { t } = useTranslation('plan')
  const { t: tr } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  // Stops are kept as airport codes: a city without a hotel is named as a city
  const cityOf = useAirportCities(searchData?.destinations || [])
  if (!pkg) return null
  const applied = isPackageApplied(selections, pkg)
  const conflicts = applied ? [] : packageConflicts(selections, pkg)
  const disabled = applied || !!disabledReason
  const planTotal = applied ? computePlanCost(selections, searchData) : null
  const showPlanTotal = planTotal !== null && Math.round(planTotal) !== Math.round(pkg.total)
  const over = pkg.budget?.status === 'over'
  const travellers = partySize(searchData).travellers
  // What the package total does not count (an item without a price is never $0)
  const uncounted = planCostDetail(pkg.selections, searchData).unknown

  // Toggle one package entry into My Plan. Single-slot kinds (flight/hotel/sim)
  // take an explicit null to deselect; list kinds toggle internally.
  const addEntry = (entry) => {
    if (!onSelect || !entry) return
    const sel = entrySelected(entry, selections)
    if (entry.type === 'flight' || entry.type === 'hotel' || entry.type === 'sim') {
      onSelect(entry.type, sel ? null : entry.item)
    } else {
      onSelect(entry.type, entry.item)
    }
  }

  return (
    <div className={embedded ? 'p-4' : 'bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 p-4'}>
      <ItemDetailModal
        open={!!detail}
        content={detail ? entryModalContent(detail, t, tr) : null}
        isSelected={!!detail && entrySelected(detail, selections)}
        onAddToPlan={() => addEntry(detail)}
        onClose={() => setDetail(null)}
      />
      {embedded ? (
        <p className="text-xs text-gray-500 mb-2">{t('best.subtitle')}</p>
      ) : (
        <div className="flex items-center gap-2 mb-2">
          <div className="w-7 h-7 shrink-0 rounded-lg bg-gradient-to-br from-teal-500 to-emerald-500 flex items-center justify-center">
            <Package size={14} className="text-white" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-gray-800">{t('best.title')}</h3>
            <p className="text-xs text-gray-500">{t('best.subtitle')}</p>
          </div>
        </div>
      )}

      <ul className="divide-y divide-gray-100">
        {pkg.items.map((entry, i) => (
          <Row key={`${entry.type}-${i}`} entry={entry} onDetails={setDetail} />
        ))}
      </ul>

      <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-xs text-gray-500">{t('best.total')}</span>
        <span className="text-base font-bold text-gray-900">{usd(pkg.total)}</span>
        {pkg.budget && pkg.budget.status !== 'unknown' && (
          <span
            className={`text-xs font-semibold px-2 py-0.5 rounded-full border ${
              over ? 'bg-red-50 text-red-700 border-red-200' : 'bg-emerald-50 text-emerald-700 border-emerald-200'
            }`}
          >
            {pkg.budget.label}
          </span>
        )}
      </div>
      {showPlanTotal && <p className="text-xs text-gray-600 mt-1">{t('best.myPlanTotal', { amount: usd(planTotal) })}</p>}
      {pkg.budget?.status === 'unknown' && <p className="text-xs text-gray-700 mt-1">{pkg.budget.label}</p>}
      <p className="text-xs text-gray-600 mt-1">{t('best.partyTotal', { count: travellers })}</p>
      {uncounted.length > 0 && (
        <p className="text-xs text-gray-800 mt-1" data-testid="package-unknown">
          {t('cost.unknown', { count: uncounted.length, names: unknownNames(uncounted, t, cityOf).join(', ') })}
        </p>
      )}
      {travellers > 1 && <p className="text-xs text-gray-600 mt-1">{t('best.rowsNote')}</p>}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onApply}
          data-tid="plan.best-apply"
          disabled={disabled}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-1 ${
            disabled
              ? 'bg-gray-50 text-gray-400 border-gray-200 cursor-not-allowed'
              : 'bg-teal-700 text-white border-teal-600 hover:bg-teal-800'
          }`}
        >
          {applied && <Check size={12} />}
          {applied ? t('best.added') : t('best.add')}
        </button>
        {applied && canUndo && (
          <button
            type="button"
            onClick={onUndo}
            data-tid="plan.best-undo"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border bg-white text-gray-700 border-gray-200 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-1"
          >
            <Undo2 size={12} />{t('best.undo')}
          </button>
        )}
      </div>
      <div aria-live="polite" className="text-xs mt-1.5">
        {disabledReason ? (
          <p className="text-amber-700">{disabledReason}</p>
        ) : conflicts.length > 0 ? (
          <p className="text-gray-500">{t('best.replaces', { items: joinLabels(conflicts.map((c) => t(`best.conflict.${c.toLowerCase()}`)), t) })}</p>
        ) : applied ? (
          <p className="text-emerald-700">{t('best.added')}</p>
        ) : null}
      </div>
    </div>
  )
}
