import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Star, Clock, Check, Plus, ExternalLink, MapPin, X, Info } from 'lucide-react'
import { safeUrl } from '../utils/planPrint'
import { fmtNumber } from '../i18n/format'
import ItemDetailModal from './ItemDetailModal'

const LINK_REL = 'noopener noreferrer'
const cityName = (c) => String(c || '').split(',')[0].trim()

// Build the detail-modal `content` for a walking tour. Labels come from the
// shared `results:detail.*` block (tr); every row is feature-detected.
function tourModalContent(tour, tr) {
  const rows = [{ type: 'facts', items: [
    { label: tr('detail.duration'), value: tour.duration },
    { label: tr('detail.meetingPoint'), value: tour.meeting_point },
    { label: tr('detail.price'), value: tour.price_note || (tour.is_free ? tr('detail.free') : null) },
    { label: tr('detail.rating'), value: tour.rating != null ? Number(tour.rating).toFixed(1) : null },
    { label: tr('detail.provider'), value: tour.provider },
  ] }]
  if (tour.languages?.length) rows.push({ type: 'chips', title: tr('detail.languages'), items: tour.languages })
  if (tour.highlights?.length) rows.push({ type: 'bullets', title: tr('detail.highlights'), items: tour.highlights })
  // C4: the About is the COMPLETE text — the provider's full detail-page text
  // (`about`) when present, else the full `description`, else the reason.
  // Never clamped or shortened here.
  const text = (v) => (typeof v === 'string' && v.trim() ? v.trim() : null)
  const desc = text(tour.about) || text(tour.description)
  if (desc) rows.push({ type: 'paragraph', title: tr('detail.about'), text: desc })
  // Only our short AI reason exists: label it as a summary, not the provider's About.
  else if (text(tour.reason)) rows.push({ type: 'paragraph', title: tr('detailAbout.summary'), text: text(tour.reason) })
  return {
    title: tour.name, subtitle: tour.provider, kind: 'walkingTour', accent: 'green', rows,
    bookingUrl: tour.url, bookingLabel: tr('detail.book'),
  }
}

function CityChip({ city }) {
  if (!city) return null
  return (
    <span data-testid="city-chip" className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-indigo-50 text-indigo-600 border border-indigo-200 text-[10px] font-semibold whitespace-nowrap">
      <MapPin size={9} /> {cityName(city)}
    </span>
  )
}

function TourImage({ src }) {
  const [failed, setFailed] = useState(false)
  const safe = safeUrl(src)
  if (!safe || failed) return null
  return (
    <img src={safe} alt="" loading="lazy" referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="w-full h-32 object-cover rounded-lg mb-3" />
  )
}

function TourCard({ tour, isSelected, showCity, onSelect, onDetails }) {
  const { t } = useTranslation('itinerary')
  const { t: tr } = useTranslation('results')
  const href = safeUrl(tour.url)
  const stop = e => e.stopPropagation()
  return (
    <div
      onClick={() => onSelect('walking_tours', tour)}
      className={`border rounded-xl p-4 cursor-pointer transition-all ${isSelected ? 'border-lime-400 ring-2 ring-lime-300 bg-lime-50' : 'border-gray-200 hover:shadow-md'}`}
    >
      <TourImage src={tour.image_url} />
      <div className="flex items-start justify-between mb-2 gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-sky-100 text-sky-700">{tour.provider}</span>
          {tour.top_pick && <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-700">{t('tours.topPick')}</span>}
        </div>
        <button type="button" aria-label={t(isSelected ? 'tours.removeAria' : 'tours.addAria', { name: tour.name })}
          data-tid="tours.toggle"
          onClick={e => { e.stopPropagation(); onSelect('walking_tours', tour) }}
          className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${isSelected ? 'bg-lime-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-lime-100 hover:text-lime-700'}`}>
          {isSelected ? <><Check size={11} /> {t('tours.added')}</> : <><Plus size={11} /> {t('tours.add')}</>}
        </button>
      </div>
      <h3 className="font-semibold text-gray-900 mb-1">
        {href
          ? <a data-tid="tours.title-link" href={href} target="_blank" rel={LINK_REL} onClick={stop} className="hover:underline">{tour.name}</a>
          : tour.name}
      </h3>
      <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500 mb-1.5">
        {tour.rating != null && (
          <span className="text-amber-600 font-semibold flex items-center gap-0.5">
            <Star size={10} className="fill-amber-400 text-amber-400" />
            {Number(tour.rating).toFixed(1)}
            {tour.review_count ? <span className="text-gray-400 font-normal ml-0.5">({t('tours.reviews', { count: tour.review_count, formatted: fmtNumber(tour.review_count) })})</span> : null}
          </span>
        )}
        {tour.duration && <span className="flex items-center gap-1"><Clock size={10} />{tour.duration}</span>}
        {tour.price_note && <span className="text-green-600 font-medium">{tour.price_note}</span>}
      </div>
      {tour.reason && <p className="text-xs italic text-gray-600 mb-2">{tour.reason}</p>}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
        {showCity && <CityChip city={tour.city} />}
        <button type="button" data-tid="results.tour.details"
          onClick={e => { e.stopPropagation(); onDetails(tour) }}
          className="flex items-center gap-1 text-xs text-gray-500 hover:text-gray-800 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 rounded">
          <Info size={10} /> {tr('detail.view')}
        </button>
        {href && (
          <a data-tid="tours.booking-link" href={href} target="_blank" rel={LINK_REL} onClick={stop}
            className="flex items-center gap-1 text-xs text-lime-600 hover:text-lime-700 font-medium">
            <ExternalLink size={10} /> {t('tours.viewOn', { provider: tour.provider })}
          </a>
        )}
      </div>
    </div>
  )
}

// Top picks first within each city; cities keep their incoming (journey) order.
function sortTopPicksPerCity(results) {
  const groups = new Map()
  for (const t of results) {
    const key = cityName(t.city)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(t)
  }
  return [...groups.values()].flatMap(group =>
    [...group].sort((a, b) => Number(!!b.top_pick) - Number(!!a.top_pick)))
}

function sourceLabel(t, s, multiCity) {
  const name = multiCity && s.city ? `${s.provider} · ${cityName(s.city)}` : s.provider
  if (s.status === 'error') return t('tours.sourceUnavailable', { name })
  if (s.status === 'none') return t('tours.sourceCount', { name, n: 0 })
  return t('tours.sourceCount', { name, n: s.count })
}

// One selected walking tour in the My Plan drawer.
export function WalkingTourPlanRow({ tour, onRemove }) {
  const { t } = useTranslation('itinerary')
  const href = safeUrl(tour.url)
  return (
    <div className="flex items-start justify-between border-b border-teal-100 last:border-0 pb-1.5 last:pb-0">
      <div className="flex-1 min-w-0 mr-2">
        <p className="text-xs font-medium text-gray-800">{tour.name}</p>
        <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
          {tour.provider && <span>{tour.provider}</span>}
          {tour.city && <span className="truncate">{tour.city}</span>}
        </div>
        {href && (
          <a data-tid="tours.source-link" href={href} target="_blank" rel={LINK_REL} className="flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('tours.details')}</a>
        )}
      </div>
      <button type="button" aria-label={t('tours.removeAria', { name: tour.name })} data-tid="tours.plan-remove" onClick={() => onRemove(tour)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
    </div>
  )
}

export default function WalkingToursSection({ data, selections, onSelect }) {
  const { t } = useTranslation('itinerary')
  const { t: tr } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const selected = selections?.walking_tours || []
  const isTourSelected = (tour) => selected.some(s => s.url === tour.url)
  if (data?.error) {
    return <div className="p-4 text-sm text-gray-500">{t('tours.unreachable')}</div>
  }
  const results = data?.results || []
  if (!results.length) {
    return <div className="p-4 text-sm text-gray-500">{t('tours.none')}</div>
  }
  const sorted = sortTopPicksPerCity(results)
  const showCity = new Set(results.map(t => cityName(t.city)).filter(Boolean)).size > 1
  const sources = data?.sources || []
  const multiCitySources = showCity || new Set(sources.map(s => cityName(s.city)).filter(Boolean)).size > 1
  return (
    <div className="p-4">
      <ItemDetailModal open={!!detail} content={detail ? tourModalContent(detail, tr) : null}
        isSelected={!!detail && isTourSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('walking_tours', detail) }}
        onClose={() => setDetail(null)} />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {sorted.map((tour, i) => (
          <TourCard key={tour.id || tour.url || i} tour={tour} showCity={showCity}
            isSelected={isTourSelected(tour)} onSelect={onSelect} onDetails={setDetail} />
        ))}
      </div>
      {sources.length > 0 && (
        <p data-testid="walking-tours-sources" className="text-xs text-gray-400 mt-3">
          {t('tours.searched')}{' '}
          {sources.map((s, i) => {
            const href = s.status === 'ok' ? safeUrl(s.url) : null
            const label = sourceLabel(t, s, multiCitySources)
            return (
              <span key={`${s.provider_key}-${s.city}-${i}`}>
                {i > 0 && (multiCitySources ? ', ' : ' · ')}
                {href
                  ? <a data-tid="tours.card-link" href={href} target="_blank" rel={LINK_REL} className="hover:underline">{label}</a>
                  : label}
              </span>
            )
          })}
        </p>
      )}
    </div>
  )
}
