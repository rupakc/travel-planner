import TimelineView from '../TimelineView'
import TripMap from '../TripMap'

// Itinerary Studio (Workspace v2, Itinerary tab): stacked, full-width panes — the
// interactive route map first, then the day-by-day timeline below it, one after
// the other (never side-by-side). Reuses the app's existing TimelineView and
// TripMap as-is. Full itinerary editing remains in the classic cards view and the
// My Plan drawer; in-Studio editing is a tracked follow-up.
export default function ItineraryStudio({ itineraryData, weatherData, searchData, stressTest = null }) {
  const days = itineraryData?.days || []
  const hasRoute = days.some((d) => (d.slots || []).some((s) => s.lat != null && s.lng != null))

  return (
    <div data-tid="workspace.itinerary-studio" className="space-y-5">
      {hasRoute && (
        <div className="w-full" data-tid="workspace.itinerary-map">
          <TripMap days={days} />
        </div>
      )}
      <div className="w-full min-w-0 space-y-5">
        <TimelineView itineraryData={itineraryData} weatherData={weatherData} searchData={searchData} />
      </div>
      {stressTest}
    </div>
  )
}
