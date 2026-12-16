import TimelineView from '../TimelineView'
import TripMap from '../TripMap'

// Itinerary Studio (Workspace v2, Itinerary tab): a split-screen that puts the
// day-by-day timeline beside an interactive map of the route. On large screens
// the map is sticky so it stays in view while the timeline scrolls; on small
// screens the panes stack (map first). Reuses the app's existing TimelineView
// and TripMap as-is. Full itinerary editing remains in the classic cards view
// and the My Plan drawer; in-Studio editing is a tracked follow-up.
export default function ItineraryStudio({ itineraryData, weatherData, searchData, stressTest = null }) {
  const days = itineraryData?.days || []
  const hasRoute = days.some((d) => (d.slots || []).some((s) => s.lat != null && s.lng != null))

  return (
    <div data-tid="workspace.itinerary-studio" className="space-y-5">
      <div className={hasRoute ? 'grid grid-cols-1 items-start gap-5 lg:grid-cols-5' : ''}>
        {hasRoute && (
          <div className="order-first lg:order-last lg:col-span-2">
            <div className="lg:sticky lg:top-4" data-tid="workspace.itinerary-map">
              <TripMap days={days} />
            </div>
          </div>
        )}
        <div className={`min-w-0 space-y-5 ${hasRoute ? 'lg:col-span-3' : ''}`}>
          <TimelineView itineraryData={itineraryData} weatherData={weatherData} searchData={searchData} />
        </div>
      </div>
      {stressTest}
    </div>
  )
}
