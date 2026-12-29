import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { fmtDate } from '../../i18n/format'
import { tripPath } from '../../journey/paths'

const fmt = (iso) => fmtDate(iso, { dateStyle: 'medium', timeZone: 'UTC' })

export function tripDates(trip) {
  if (!trip.start_date) return ''
  const start = fmt(trip.start_date)
  return trip.end_date && trip.end_date !== trip.start_date ? `${start} – ${fmt(trip.end_date)}` : start
}

export default function TripCard({ trip }) {
  const { t } = useTranslation('trips')
  const dates = tripDates(trip)
  return (
    <Link
      to={tripPath(trip.id)}
      data-tid={`trips-card-${trip.id}`}
      className="block min-h-[44px] rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-teal-600"
    >
      <div className="flex items-center gap-2">
        <span className="font-semibold text-slate-900">{trip.title}</span>
        {trip.access && trip.access !== 'owner' && (
          <span data-tid="trips-card-shared" className="shrink-0 rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-medium text-teal-800">
            {t('card.shared')}
          </span>
        )}
      </div>
      {trip.destination && <div className="text-sm text-slate-600">{trip.destination}</div>}
      <div className="mt-1 text-xs text-slate-500">{dates || t('card.noDates')}</div>
    </Link>
  )
}
