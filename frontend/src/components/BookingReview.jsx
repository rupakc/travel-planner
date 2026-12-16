import { useTranslation } from 'react-i18next'
import { Plane, BedDouble, Car, Ticket, ArrowRight, Sparkles, RotateCcw } from 'lucide-react'
import { fmtCurrency } from '../i18n/format'
import { tripFromBooking } from '../utils/bookingTrip'

// Reviews the reservations parsed from a booking confirmation (the
// BookingPreview from POST /api/import/booking) before the traveller plans a
// trip around them. Read-only and honest: it shows only what the parser
// returned, labels prices as observed, and never invents a figure.

function Price({ amount, currency }) {
  if (amount == null) return null
  const text = currency ? fmtCurrency(amount, currency) : String(amount)
  return <span className="text-sm font-semibold text-gray-900 dark:text-gray-100">{text}</span>
}

function Conf({ code, label }) {
  if (!code) return null
  return <span className="text-xs text-gray-500 dark:text-gray-400">{label}: <span className="font-mono">{code}</span></span>
}

export default function BookingReview({ preview, onPlanTrip, onStartOver }) {
  const { t } = useTranslation('sections')
  const flights = preview?.flights || []
  const stays = preview?.stays || []
  const ground = preview?.ground || []
  const trip = tripFromBooking(preview)
  const canPlan = Boolean(trip.destination)

  return (
    <div className="space-y-5" data-tid="booking.review">
      <div className="text-center">
        <h2 className="font-display text-xl font-bold text-gray-900 sm:text-2xl dark:text-gray-100">{t('booking.reviewHeading')}</h2>
        <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">{t('booking.reviewSub')}</p>
      </div>

      {flights.length > 0 && (
        <section aria-labelledby="booking-flights">
          <h3 id="booking-flights" className="mb-2 flex items-center gap-2 text-sm font-semibold text-gray-700 dark:text-gray-200">
            <Plane size={15} aria-hidden="true" /> {t('booking.flights')}
          </h3>
          <ul className="space-y-2">
            {flights.map((f, i) => (
              <li key={i} className="rounded-xl border border-gray-200 p-3 dark:border-gray-700" data-tid="booking.flight">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
                    <span>{f.origin || '—'}</span><ArrowRight size={13} aria-hidden="true" /><span>{f.destination || '—'}</span>
                  </div>
                  <Price amount={f.price_amount} currency={f.price_currency} />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-gray-500 dark:text-gray-400">
                  {(f.airline || f.flight_number) && <span>{[f.airline, f.flight_number].filter(Boolean).join(' · ')}</span>}
                  {f.depart_at && <span>{f.depart_at}{f.arrive_at ? ` → ${f.arrive_at}` : ''}</span>}
                  {f.cabin && <span>{f.cabin}</span>}
                  <Conf code={f.confirmation} label={t('booking.conf')} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {stays.length > 0 && (
        <section aria-labelledby="booking-stays">
          <h3 id="booking-stays" className="mb-2 flex items-center gap-2 text-sm font-semibold text-gray-700 dark:text-gray-200">
            <BedDouble size={15} aria-hidden="true" /> {t('booking.stays')}
          </h3>
          <ul className="space-y-2">
            {stays.map((s, i) => (
              <li key={i} className="rounded-xl border border-gray-200 p-3 dark:border-gray-700" data-tid="booking.stay">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-gray-900 dark:text-gray-100">{s.name || s.city || '—'}</span>
                  <Price amount={s.price_amount} currency={s.price_currency} />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-gray-500 dark:text-gray-400">
                  {s.city && s.name && <span>{s.city}</span>}
                  {(s.check_in || s.check_out) && <span>{[s.check_in, s.check_out].filter(Boolean).join(' → ')}</span>}
                  {s.room && <span>{s.room}</span>}
                  <Conf code={s.confirmation} label={t('booking.conf')} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {ground.length > 0 && (
        <section aria-labelledby="booking-ground">
          <h3 id="booking-ground" className="mb-2 flex items-center gap-2 text-sm font-semibold text-gray-700 dark:text-gray-200">
            <Car size={15} aria-hidden="true" /> {t('booking.ground')}
          </h3>
          <ul className="space-y-2">
            {ground.map((g, i) => (
              <li key={i} className="rounded-xl border border-gray-200 p-3 dark:border-gray-700" data-tid="booking.ground-item">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
                    <Ticket size={13} aria-hidden="true" />{g.provider || t(`booking.kind.${g.kind}`, g.kind)}
                  </span>
                  <Price amount={g.price_amount} currency={g.price_currency} />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-gray-500 dark:text-gray-400">
                  {g.detail && <span>{g.detail}</span>}
                  {(g.start_at || g.end_at) && <span>{[g.start_at, g.end_at].filter(Boolean).join(' → ')}</span>}
                  <Conf code={g.confirmation} label={t('booking.conf')} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <button type="button" onClick={onStartOver} data-tid="booking.start-over"
          className="inline-flex items-center justify-center gap-1.5 text-sm font-medium text-gray-500 hover:text-gray-700 dark:text-gray-400">
          <RotateCcw size={14} aria-hidden="true" /> {t('booking.startOver')}
        </button>
        <button type="button" onClick={() => onPlanTrip(trip)} disabled={!canPlan} data-tid="booking.plan-trip"
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-teal-700 px-4 py-2.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-40">
          <Sparkles size={16} aria-hidden="true" /> {t('booking.planTrip')}
        </button>
      </div>
      {!canPlan && (
        <p className="text-center text-xs text-gray-400">{t('booking.noDestination')}</p>
      )}
    </div>
  )
}
