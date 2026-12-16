import { useTranslation } from 'react-i18next'
import { MapPin, Navigation as NavigationIcon, Clock } from 'lucide-react'

// On-Trip "Right Now" card (Workspace v2): while the trip is under way, surfaces
// the current and next scheduled stop with one-tap navigation, at the top of the
// workspace. Renders nothing before/after the trip, so it is invisible for the
// common "planning a future trip" case. Pure/derived; `now` is injectable for
// tests.
const PERIODS = ['morning', 'afternoon', 'evening', 'night']

function periodOf(hour) {
  if (hour < 12) return 'morning'
  if (hour < 17) return 'afternoon'
  if (hour < 21) return 'evening'
  return 'night'
}

function parseISO(d) {
  if (typeof d !== 'string') return null
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(d.trim())
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null
}

function mapsHref(slot) {
  if (!slot) return null
  if (typeof slot.lat === 'number' && typeof slot.lng === 'number') {
    return `https://www.google.com/maps/search/?api=1&query=${slot.lat},${slot.lng}`
  }
  const q = slot.location || slot.activity
  return q ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}` : null
}

export default function RightNowCard({ itinerary, searchData, now = new Date() }) {
  const { t } = useTranslation('sections')

  const dep = parseISO(searchData?.departure_date)
  const ret = parseISO(searchData?.return_date) || dep
  if (!dep) return null
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  if (midnight < dep || (ret && midnight > ret)) return null // not during the trip

  const dayNumber = Math.floor((midnight - dep) / 86400000) + 1
  const days = itinerary?.days || []
  const day = days.find((d) => d.day_number === dayNumber) || days[dayNumber - 1]
  const slots = (day?.slots) || []

  const pi = PERIODS.indexOf(periodOf(now.getHours()))
  const indexed = slots.map((s) => ({ s, pidx: PERIODS.indexOf(s.time_of_day) }))
  const current = [...indexed].reverse().find((x) => x.pidx !== -1 && x.pidx <= pi)?.s || null
  const next = indexed.find((x) => x.pidx !== -1 && x.pidx > pi)?.s || (current ? null : slots[0] || null)

  const Row = ({ label, slot }) => {
    const href = mapsHref(slot)
    return (
      <div className="rounded-xl bg-white/15 p-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-white/70">{label}</p>
        <p className="mt-0.5 font-semibold text-white">{slot.activity || '—'}</p>
        {slot.location && (
          <p className="mt-0.5 flex items-center gap-1 text-sm text-white/80"><MapPin size={12} aria-hidden="true" />{slot.location}</p>
        )}
        {href && (
          <a href={href} target="_blank" rel="noopener noreferrer" data-tid="workspace.now.maps"
            className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-white/90 px-3 py-1.5 text-sm font-medium text-gray-900 hover:bg-white">
            <NavigationIcon size={13} aria-hidden="true" />{t('page.now.openMaps')}
          </a>
        )}
      </div>
    )
  }

  return (
    <div data-tid="workspace.right-now" className="rounded-2xl bg-gradient-to-br from-teal-600 to-emerald-600 p-4 text-white shadow-md">
      <h3 className="mb-3 flex items-center gap-2 font-semibold"><Clock size={16} aria-hidden="true" />{t('page.now.title')}</h3>
      {current || next ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {current && <Row label={t('page.now.rightNow')} slot={current} />}
          {next && <Row label={t('page.now.upNext')} slot={next} />}
        </div>
      ) : (
        <p className="text-sm text-white/85">{t('page.now.nothing')}</p>
      )}
    </div>
  )
}
