import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Calendar, ChevronDown } from 'lucide-react'
import TimelineView from '../TimelineView'
import TripMap from '../TripMap'
import SectionFooter from '../SectionFooter'

// Itinerary Studio (Workspace v2, Itinerary tab): the interactive route map first,
// then the day-by-day timeline below it (never side-by-side). The timeline's daily
// cards are enclosed in ONE "Itinerary" accordion that matches the other section
// cards (same header, accent and chevron) and is closed by default. The map sits in
// its own stacking context (relative z-0 isolate) so its Leaflet panes/controls never
// paint over the sections below it on scroll.
export default function ItineraryStudio({
  itineraryData, weatherData, searchData, stressTest = null,
  itineraryEdits, onAddItineraryAll, onAddItineraryDay, onUndoItineraryAll, onAddItinerarySlot, selectedSlotKeys,
}) {
  const { t } = useTranslation('results')
  const [open, setOpen] = useState(false)
  const days = itineraryData?.days || []
  const hasRoute = days.some((d) => (d.slots || []).some((s) => s.lat != null && s.lng != null))
  const bodyId = 'section-body-itinerary_studio'

  return (
    <div data-tid="workspace.itinerary-studio" className="space-y-5">
      {hasRoute && (
        <div className="w-full relative z-0 isolate" data-tid="workspace.itinerary-map">
          <TripMap days={days} />
        </div>
      )}
      <div
        id="section-itinerary_studio"
        className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500"
        style={{ scrollMarginTop: '12rem' }}
      >
        <div
          onClick={() => setOpen((o) => !o)}
          className={`flex items-center gap-3 px-4 py-3.5 w-full text-left border-l-4 border-l-teal-400 bg-teal-50/30 bg-white cursor-pointer transition-colors hover:bg-gray-50/80 ${open ? 'rounded-t-xl' : 'rounded-xl'}`}
        >
          <h2 className="font-semibold text-base text-slate-800 flex-1 min-w-0">
            <button
              type="button"
              data-tid="workspace.itinerary-toggle"
              aria-expanded={open}
              aria-controls={open ? bodyId : undefined}
              onClick={(e) => { e.stopPropagation(); setOpen((o) => !o) }}
              className="flex items-center gap-3 w-full text-left rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400"
            >
              <Calendar size={18} className="text-teal-600" aria-hidden="true" />
              <span className="min-w-0">{t('agents.itinerary.label')}</span>
            </button>
          </h2>
          <ChevronDown size={16} aria-hidden="true" className={`text-slate-400 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
        </div>
        {open && (
          <div id={bodyId} className="min-w-0">
            <TimelineView itineraryData={itineraryData} weatherData={weatherData} searchData={searchData}
              itineraryEdits={itineraryEdits} selectedSlotKeys={selectedSlotKeys}
              onAddItineraryAll={onAddItineraryAll} onAddItineraryDay={onAddItineraryDay}
              onUndoItineraryAll={onUndoItineraryAll} onAddItinerarySlot={onAddItinerarySlot} />
            <div className="px-4 pb-4">
              <SectionFooter
                onCollapse={() => setOpen(false)}
                onScrollTop={() => document.getElementById('section-itinerary_studio')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                tidPrefix="itinerary.studio" />
            </div>
          </div>
        )}
      </div>
      {stressTest}
    </div>
  )
}
