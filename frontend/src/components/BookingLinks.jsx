import { ExternalLink } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { bookingLinks } from '../utils/deeplinks'

// "Book this trip" card for the Workspace Deals & Budget tab: outbound,
// pre-filled search deep-links (Google Flights, Skyscanner, Booking.com,
// Viator) built from the trip, grouped by kind. Non-transactional — each link
// opens the provider's own site in a new tab. Renders nothing when no link
// applies (e.g. a trip with no origin/dates).
export default function BookingLinks({ trip }) {
  const { t } = useTranslation('sections')
  if (!trip) return null
  const dest = trip.destinations?.length ? trip.destinations[0] : trip.destination
  const links = bookingLinks({
    origin: trip.origin,
    destination: dest,
    departureDate: trip.departure_date,
    returnDate: trip.return_date,
    adults: trip.adults || trip.num_travelers || 1,
    children: trip.children || 0,
    rooms: 1,
    city: dest,
  })
  if (!links.length) return null

  const groups = [
    ['flights', t('page.booking.flights')],
    ['hotels', t('page.booking.stay')],
    ['activities', t('page.booking.activities')],
  ]

  return (
    <div data-tid="booking.links" className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden">
      <div className="bg-gradient-to-br from-sky-500 to-emerald-500 px-4 py-3 text-white">
        <h3 className="font-semibold">{t('page.booking.title')}</h3>
      </div>
      <div className="space-y-3 p-4">
        {groups.map(([kind, label]) => {
          const ls = links.filter((l) => l.kind === kind)
          if (!ls.length) return null
          return (
            <div key={kind}>
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-gray-500">{label}</p>
              <div className="flex flex-wrap gap-2">
                {ls.map((l) => (
                  <a
                    key={l.provider}
                    href={l.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-tid={`booking.link.${l.provider}`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm font-medium text-gray-800 transition-colors hover:bg-gray-100"
                  >
                    {l.label}
                    <ExternalLink size={13} className="text-gray-400" aria-hidden="true" />
                  </a>
                ))}
              </div>
            </div>
          )
        })}
        <p className="text-xs text-gray-400">{t('page.booking.note')}</p>
      </div>
    </div>
  )
}
